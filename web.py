"""CatalogARR: the page, the selection of each user, and list export in the form Radarr and Sonarr read. The connection to them is in programs.py, collections in Jellyfin are in jellyfin.py."""
import functools, html, itertools, json, os, re, sys, threading, time, unicodedata, urllib.parse
from http.cookies import CookieError, SimpleCookie
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import extras, jellyfin, programs, search, title_requests, users

WEB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web")
LOCK = threading.Lock()
TOP, MIN_COUNT, MAX_COUNT = 250, 10, 1000
MAX_LISTS = 50
PREFIX = {"film": "", "series": "series-"}
CRITICS = {"sight-and-sound", "metacritic", "rotten-tomatoes", "afi"}
NAMES = {"popular": "Popular", "upcoming": "Coming to cinemas", "series-popular": "Popular", "series-upcoming": "Coming to TV",
         "sight-and-sound": "Sight and Sound", "metacritic": "Metacritic", "rotten-tomatoes": "Rotten Tomatoes", "afi": "AFI"}  # as in web/app.js
BUILT_IN = {i + k for i in PREFIX.values() for k in ("top", "popular", "upcoming", "my-list")} | CRITICS

PERSONAL = {"my-list", "series-my-list"}
COOKIE = "catalogarr"
ADMIN_ONLY = {"/settings", "/programs", "/users", "/jellyfin", "/sync"}
COMMANDS = ADMIN_ONLY | {"/setup", "/login", "/logout", "/password", "/theme", "/my-list", "/add", "/requests"}


def load(folder, name, default):
    try:
        with open(os.path.join(folder, name), encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return default


def save(folder, name, d):
    path = os.path.join(folder, name)
    with open(path + ".new", "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False)
    os.replace(path + ".new", path)


def settings(folder):
    p = {"top": TOP, "series_top": TOP, "lists": [], "order": [], **load(folder, "settings.json", {})}
    return {**p, "lists": [{"kind": "film", **l} for l in p["lists"]]}


def whole(v, low, high):
    if type(v) is not int or not low <= v <= high:
        raise ValueError
    return v


def clean_settings(d, old):
    """Returns clean settings. The id of a list is part of the address Radarr or Sonarr reads, so it, the kind and the search never change after creation."""
    before = {l["id"]: l for l in old["lists"]}
    if not isinstance(d["lists"], list) or len(d["lists"]) > MAX_LISTS:
        raise ValueError
    new = []
    for l in d["lists"]:
        name, genre = l["name"].strip(), l.get("genre") or ""
        year_from, year_to = (whole(l[k], 1900, 2100) if l.get(k) else None for k in ("from", "to"))
        if not 0 < len(name) <= 40 or not re.fullmatch(r"[A-Za-z-]{0,20}", genre) or (year_from and year_to and year_from > year_to):
            raise ValueError
        made = before.get(l.get("id"))
        kind = made["kind"] if made else l.get("kind", "film")
        if kind not in PREFIX:
            raise ValueError
        new.append({"id": l.get("id") or "", "kind": kind, "name": name, "count": whole(l["count"], 1, MAX_COUNT), "genre": genre, "from": year_from, "to": year_to})
        if (made or l).get("sort"):
            sort = l.get("sort", (made or {}).get("sort"))
            if sort not in search.ORDERS:
                raise ValueError
            new[-1].update(**search.clean(made or l, kind), sort=sort)
    taken = {"settings", *BUILT_IN}
    for l in sorted(new, key=lambda l: not l["id"]):  # existing ones first, so a new one cannot take their id
        if l["id"]:
            if not re.fullmatch(r"[a-z0-9-]{1,50}", l["id"]) or l["id"] in taken:
                raise ValueError
        else:
            ascii_ = unicodedata.normalize("NFKD", l["name"].lower().replace("đ", "d")).encode("ascii", "ignore").decode()
            base = re.sub(r"[^a-z0-9]+", "-", ascii_).strip("-") or "list"
            l["id"] = next(o for n in itertools.count(1) if (o := base if n == 1 else "%s-%d" % (base, n)) not in taken)
        taken.add(l["id"])
    order = d.get("order", [])
    if not isinstance(order, list) or len(order) > 100 or not all(isinstance(i, str) for i in order):
        raise ValueError
    allowed_ids = BUILT_IN | {l["id"] for l in new}
    return {**{k: whole(d[k], MIN_COUNT, MAX_COUNT) for k in ("top", "series_top")}, "lists": new, "order": [i for i in dict.fromkeys(order) if i in allowed_ids]}


def pick(ranked, l):
    return [f for f in ranked if (not l["genre"] or l["genre"] in f["genres"])
            and (not l["from"] or f["year"] >= l["from"]) and (not l["to"] or f["year"] <= l["to"])][:l["count"]]


def all_lists(folder):
    """All lists by their name in the address. Films and series are never mixed: Radarr reads films, Sonarr reads series."""
    d, p, output = load(folder, "titles.json", {}), settings(folder), {}
    for kind, prefix in PREFIX.items():
        v = d.get(kind, {})
        ranked = v.get("ranked", [])
        output[prefix + "top"] = ranked[:p[prefix.replace("-", "_") + "top"]]
        output.update({l["id"]: pick(ranked, l) for l in p["lists"] if l["kind"] == kind and not l.get("sort")})
        output.update({prefix + k: v.get(k, []) for k in ("popular", "upcoming")})
    output.update({k: l for k, l in d.get("critics", {}).items() if k in CRITICS})
    if saved := [l for l in p["lists"] if l.get("sort")]:
        known = {**search.details(folder), **{f["id"]: f for l in output.values() for f in l}, **{f["id"]: f for v in PREFIX for f in d.get(v, {}).get("ranked", [])}}
        output.update({l["id"]: [with_details(f, known) for f in search.find(folder, l)[0]] for l in saved})
    return output


def with_details(f, known):
    return {**f, **{k: v for k, v in known.get(f["id"], {}).items() if k in search.SHOWN and v}}


def shared_lists(folder, partial=True):
    """Lists that are the same for everyone, with their names, films first. With partial=False returns None until the first download is complete."""
    d = load(folder, "titles.json", {})
    if not partial and (not d or d.get("partial")):
        return None
    p = settings(folder)
    genres = {l["id"]: l["genre"] for l in p["lists"]}
    names = {**NAMES, "top": "Top %d" % p["top"], "series-top": "Top %d" % p["series_top"], **{l["id"]: l["name"] for l in p["lists"]}}
    l = [{"id": i, "kind": list_kind(folder, i), "name": names[i], "genre": genres.get(i), "titles": t} for i, t in all_lists(folder).items()]
    l.sort(key=lambda x: x["kind"] == "series")
    # the same order as in the menu: films, series, critics, and the saved order within each group
    menu, kinds = [], {x["id"]: "critics" if x["id"] in CRITICS else x["kind"] for x in l}
    for group in ("film", "series", "critics"):
        usual = [i for i in (NAMES if group == "critics" else kinds) if kinds.get(i) == group]
        m = [i for i in p["order"] if i in usual]
        for n, i in enumerate(usual):  # one without a saved place goes after its usual predecessor, as in web/app.js
            if i not in m:
                m.insert(m.index(usual[n - 1]) + 1 if n else 0, i)
        menu += m
    return [{**x, "place": menu.index(x["id"]) + 1} for x in l]


def changed(folder):
    """Differs from the last time when the lists or the settings have been saved."""
    return [os.path.getmtime(p) if os.path.exists(p := os.path.join(folder, n)) else 0 for n in ("titles.json", "settings.json", search.DB, search.DETAILS)]


def list_kind(folder, name):
    return next((l["kind"] for l in settings(folder)["lists"] if l["id"] == name), "series" if name in BUILT_IN and name.startswith("series-") else "film")


def my_list(folder, k):
    return load(folder, users.list_file(k), [])


def get_list(folder, name, k=None):
    """Personal lists need a user, the others are the same for everyone."""
    if name in PERSONAL:
        return [f for f in my_list(folder, k) if f.get("kind", "film") == list_kind(folder, name)] if k else None
    return all_lists(folder).get(name)


def export_list(kind, l):
    if kind == "series":  # Sonarr needs the TVDB id
        return [{"title": f["title"], "tvdbId": int(f["tvdb"]), "imdbId": f["id"]} for f in l if f.get("tvdb")]
    return [{"title": f["title"], "imdb_id": f["id"]} for f in l if f.get("kind", "film") == "film"]


def known_titles(folder):
    return {f["id"]: {"kind": list_kind(folder, name), **f} for name, l in all_lists(folder).items() for f in l}


def change_list(folder, k, add, remove):
    """Accepts only ids of titles the page already has; returns the new selection."""
    with LOCK:
        everything = known_titles(folder) if add else {}
        selection = {f["id"]: f for f in my_list(folder, k)}
        for i in add:
            if i not in selection and (f := everything.get(i) or search.one_title(folder, i)):
                selection[i] = f
        for i in remove:
            selection.pop(i, None)
        save(folder, users.list_file(k), list(selection.values()))
        return list(selection.values())


class Page(SimpleHTTPRequestHandler):
    def __init__(self, *a, folder, **k):
        self.folder = folder
        super().__init__(*a, directory=WEB, **k)

    def json(self, d, code=200, cookie=None):
        b = json.dumps(d, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(b)))
        if cookie:
            self.send_header("Set-Cookie", cookie)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(b)

    def end_headers(self):
        self.send_header("Cache-Control", "no-cache")
        self.send_header("X-Content-Type-Options", "nosniff")
        super().end_headers()

    def token(self):
        try:
            c = SimpleCookie(self.headers.get("Cookie") or "").get(COOKIE)
        except CookieError:
            return None
        return c.value if c else None

    def cookie(self, t, lifetime=users.LIFETIME):
        # Secure only when the page really uses https, otherwise the browser would not keep the sign-in
        return "%s=%s; Path=/; Max-Age=%d; HttpOnly; SameSite=Lax%s" % (COOKIE, t, lifetime, "; Secure" if self.headers.get("X-Forwarded-Proto") == "https" else "")

    def allowed(self, path):
        """The signed-in user, or None after the refusal has already been sent."""
        k = users.from_session(self.folder, self.token())
        if not k:
            self.json({"error": "Please sign in."}, 401)
        elif (path in ADMIN_ONLY and not k["admin"]) or (path == "/add" and not k["can_add"]):
            self.json({"error": "Your account is not allowed to do this."}, 403)
        else:
            return k

    def do_GET(self):
        path, folder = self.path.split("?")[0], self.folder
        if path == "/session":
            k = users.from_session(folder, self.token())
            return self.json({"setup": not users.load_all(folder), "user": {**users.public(k), "listKey": k["list_key"]} if k else None})
        # export works without signing in because Radarr and Sonarr read it; personal lists therefore have the secret key of the user in the address
        if m := re.fullmatch(r"/list/(?:([0-9a-f]{32})/)?([^/]+)\.json", path):
            name = m[2]
            l = get_list(folder, name, users.from_key(folder, m[1]) if m[1] else None)
            return self.json({}, 404) if l is None else self.json(export_list(list_kind(folder, name), l))
        if path in ("/play", "/play-logo"):
            return self.play(path)
        if path not in ("/titles.json", "/library", "/programs", "/users", "/requests", "/jellyfin", "/people", "/search", "/choices", "/sync", "/title", "/scores", "/found"):
            return super().do_GET()
        if not (k := self.allowed(path)):
            return
        if path == "/titles.json":
            d = load(folder, "titles.json", None)
            return self.json({"refreshed": d["refreshed"], "errors": d["errors"], "partial": bool(d.get("partial")), "lists": all_lists(folder), "mine": my_list(folder, k), "settings": settings(folder), "play": jellyfin.playable(folder, self.titles_of(k))}) if d else self.json({}, 503)
        if path in ("/people", "/search", "/choices"):
            return self.search(path, k)
        if path == "/found":
            return self.json(programs.outcome(folder, urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query).get("id", [""])[0]))
        if path == "/title":
            q = {a: b[0] for a, b in urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query).items()}
            if not re.fullmatch(r"tt\d{7,10}", q.get("id", "")) or q.get("kind") not in PREFIX:
                return self.json({}, 400)
            return self.json(extras.about(folder, q["id"], q["kind"]))
        if path == "/scores":  # film=tt1,tt2&series=tt3
            q = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
            ids = {i: kind for kind in PREFIX for i in ",".join(q.get(kind, [])).split(",") if i}
            if not 0 < len(ids) <= 100 or not all(re.fullmatch(r"tt\d{7,10}", i) for i in ids):
                return self.json({}, 400)
            return self.json(extras.scores(folder, {int(i[2:]): kind for i, kind in ids.items()}))
        if path == "/jellyfin":
            return self.json(jellyfin.status(folder, shared_lists(folder)))
        if path == "/requests":
            return self.json(title_requests.listing(folder, k))
        self.json({"/library": programs.library, "/sync": programs.synced, "/programs": programs.status, "/users": lambda m: [users.public(x) for x in users.load_all(m)]}[path](folder))

    def search(self, path, k):
        q = {a: b[0] for a, b in urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query).items()}
        if path == "/people":
            l = search.person(self.folder, int(q["id"][2:])) if re.fullmatch(r"nm\d{7,10}", q.get("id", "")) else search.people(self.folder, q.get("q", ""))
        elif path == "/choices":
            l = search.choices(self.folder)
        else:
            try:
                d = json.loads(q["q"])
                l = clean_settings({"top": TOP, "series_top": TOP, "lists": [{"name": "x", **d, "id": ""}]}, {"lists": []})["lists"][0]
                titles, count = search.find(self.folder, {**l, "sort": l["sort"]})
            except (ValueError, KeyError, TypeError, AttributeError):
                return self.json({}, 400)
            known = {**search.details(self.folder), **self.titles_of(k)}
            titles = [with_details(f, known) for f in titles]
            l = {"titles": titles, "count": count, "play": jellyfin.playable(self.folder, {f["id"]: f for f in titles})["ids"]} if os.path.exists(os.path.join(self.folder, search.DB)) else None
        return self.json({"error": "The search data is still being downloaded from IMDb. Please try again in a few minutes."}, 503) if l is None else self.json(l)

    def play(self, path):
        """The button is a plain link, so the browser opens the new tab without a blocked pop-up."""
        k = users.from_session(self.folder, self.token())
        code, kind, b = 401, "text/html; charset=utf-8", "Please sign in."
        if k and path == "/play-logo":
            try:
                with open(os.path.join(self.folder, "play-logo.png"), "rb") as f:
                    code, kind, b = 200, "image/png", f.read()
            except FileNotFoundError:
                code, b = 404, "There is no logo."
        elif k:
            try:
                f = self.find_title(urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)["id"][0], k)
                address = jellyfin.play_address(self.folder, f)
                self.send_response(302); self.send_header("Location", address); self.send_header("Content-Length", "0")
                return self.end_headers()
            except KeyError:
                code, b = 404, "This title is not on any list."
            except programs.UserError as e:
                code, b = 503, str(e)
        if isinstance(b, str):
            b = ('<!doctype html><meta charset="utf-8"><title>CatalogARR</title><body style="font:18px system-ui;background:#101116;color:#eee;padding:12vh 24px;text-align:center">' + html.escape(b)).encode()
        self.send_response(code); self.send_header("Content-Type", kind); self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(b)

    def titles_of(self, k):
        return {f["id"]: {"kind": "film", **f} for f in my_list(self.folder, k)} | known_titles(self.folder)

    def do_POST(self):
        # the required Content-Type stops other web sites from sending commands from your browser
        length, path = int(self.headers.get("Content-Length") or 0), self.path
        if path not in COMMANDS or self.headers.get("Content-Type") != "application/json" or not 0 < length < 100_000:
            self.rfile.read(min(max(length, 0), 100_000))  # unread content would cut the connection before the answer
            self.close_connection = True
            return self.json({}, 400)
        try:
            d = json.loads(self.rfile.read(length))
            if path in ("/setup", "/login"):
                k = users.create(self.folder, d["name"], d["password"], True, admin=True) if path == "/setup" else users.sign_in(self.folder, d["name"], d["password"])
                return self.json({}, cookie=self.cookie(users.open_session(self.folder, k)))
            if k := self.allowed(path):
                getattr(self, "command_" + path[1:].replace("-", "_"))(d, k)
        except (programs.UserError, users.UserError) as e:
            self.json({"error": str(e)}, 422)
        except (ValueError, AttributeError, KeyError, TypeError):
            self.json({}, 400)

    def command_logout(self, d, k):
        users.close(self.folder, token=self.token())
        self.json({}, cookie=self.cookie("", 0))

    def command_password(self, d, k):
        users.sign_in(self.folder, k["name"], d["old"])
        users.set_password(self.folder, k["id"], d["new"], keep=self.token())
        self.json({})

    def command_theme(self, d, k):
        users.set_theme(self.folder, k["id"], d["theme"])
        self.json({})

    def command_users(self, d, k):
        r = users.manage(self.folder, d)
        if d["action"] == "remove":
            title_requests.remove(self.folder, user=d["id"])
        self.json(r)

    def command_settings(self, d, k):
        with LOCK:
            old = settings(self.folder)
            d = clean_settings(d, old)
            save(self.folder, "settings.json", d)
        kept = {l["id"] for l in d["lists"]}
        for l in old["lists"]:
            if l["id"] not in kept:
                try:  # otherwise Radarr or Sonarr would keep asking for a list that is gone
                    programs.stop_sync(self.folder, l["kind"], "/list/%s.json" % l["id"])
                except programs.UserError as e:
                    print("Import list:", l["id"], e, flush=True)
        self.json(settings(self.folder))

    def command_sync(self, d, k):
        i = d["list"]
        l = get_list(self.folder, i, k)
        if l is None:
            raise ValueError
        kind, path = list_kind(self.folder, i), "/list/%s%s.json" % (k["list_key"] + "/" if i in PERSONAL else "", i)
        if d["action"] == "on":
            if not export_list(kind, l):  # they refuse an empty list
                raise programs.UserError("There is nothing on this list yet.")
            names = {x["id"]: x["name"] for x in shared_lists(self.folder)}
            programs.sync(self.folder, kind, path, names.get(i, "My list"), k["name"], d)
        elif d["action"] == "off":
            programs.stop_sync(self.folder, kind, path)
        else:
            raise ValueError
        self.json(programs.synced(self.folder))

    def command_programs(self, d, k):
        self.json(programs.connect(self.folder, d))

    def command_jellyfin(self, d, k):
        jellyfin.manage(self.folder, d, l := shared_lists(self.folder))
        self.json(jellyfin.status(self.folder, l))

    def command_add(self, d, k):
        self.json(title_requests.add(self.folder, self.find_title(d["id"], k), k))

    def find_title(self, i, k):
        """A title from the lists, or one found with a search."""
        f = self.titles_of(k).get(i) or search.one_title(self.folder, i)
        if not f:
            raise KeyError(i)
        return f

    def command_requests(self, d, k):
        if d["action"] in ("approve", "decline"):
            if not k["admin"]:
                return self.json({"error": "Your account is not allowed to do this."}, 403)
            title_requests.decide(self.folder, d["id"], d["action"] == "approve")
        elif d["action"] == "send":
            title_requests.send(self.folder, k, self.find_title(d["id"], k))
        elif d["action"] == "cancel" and isinstance(d["id"], str):
            title_requests.remove(self.folder, title=d["id"], user=k["id"])
        else:
            raise ValueError
        self.json(title_requests.listing(self.folder, k))

    def command_my_list(self, d, k):
        add, remove = d.get("add", []), d.get("remove", [])
        if not all(isinstance(l, list) and all(isinstance(i, str) for i in l) for l in (add, remove)):
            raise ValueError
        self.json(change_list(self.folder, k, add, remove))

    def log_message(self, *a):
        pass


def fill_searches(folder):
    """Fetches descriptions and TVDB ids for the saved searches, after a change of the settings and after new titles have arrived."""
    seen = None
    while True:
        now = changed(folder)[1:3]
        if now != seen:
            try:
                l, everything = {x["id"] for x in settings(folder)["lists"] if x.get("sort")}, all_lists(folder)
                others = {f["id"] for k, v in everything.items() if k not in l for f in v}
                search.complete(folder, list({f["id"]: f for k in l for f in everything[k] if f["id"] not in others}.values()))
                seen = now
            except Exception as e:  # the thread must survive everything
                print("Search:", type(e).__name__, e, flush=True)
                time.sleep(600)
        time.sleep(5)


def numbers(folder):
    """Every title on the lists as {number: kind}; the rest of the ranking is not shown anywhere."""
    return {int(i[2:]): f["kind"] for i, f in known_titles(folder).items() if re.fullmatch(r"tt\d{7,10}", i)}


if __name__ == "__main__":
    F = sys.argv[1]
    threading.Thread(target=extras.worker, args=(F, lambda: numbers(F), lambda: changed(F)), daemon=True).start()
    threading.Thread(target=fill_searches, args=(F,), daemon=True).start()
    threading.Thread(target=jellyfin.worker, args=(F, lambda: shared_lists(F, partial=False), lambda: changed(F)), daemon=True).start()
    ThreadingHTTPServer(("", int(sys.argv[2])), functools.partial(Page, folder=F)).serve_forever()
