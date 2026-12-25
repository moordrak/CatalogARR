"""Collections in Jellyfin made from the lists: for each connected server, one collection per list with the titles that are in its library.
Only collections made by CatalogARR are ever changed or removed; they carry the id of the list, so they are recognised even in a copied Jellyfin database."""
import base64, datetime as dt, http.client, json, os, re, secrets, threading, time, urllib.error, urllib.parse, urllib.request
import coming, covers, programs, users
from programs import UserError

MARK = "CatalogARR"  # the provider id that holds the id of the list
EVERY = 3600  # seconds; new titles in the library join the collections at least this often
MAX_SERVERS = 10
LOCK, WORKING = threading.RLock(), threading.Lock()  # LOCK: the files, WORKING: one update at a time
wake, busy = threading.Event(), threading.Event()


def load(folder):
    return {"servers": [], "off": [], "covers": True, "play": {"name": "", "url": ""}, "coming": {"on": False, "path": ""}, **users.load(folder, "jellyfin.json", {})}


def load_state(folder):
    return users.load(folder, "jellyfin-state.json", {})


def remember(folder, server, **d):
    with LOCK:
        s = load_state(folder)
        s[server] = {**s.get(server, {}), **d}
        users.save(folder, "jellyfin-state.json", s)


def call(s, method, path, /, body=None, image=None, timeout=90, **query):
    r = urllib.request.Request(s["url"] + path + ("?" + urllib.parse.urlencode(query) if query else ""), base64.b64encode(image) if image else None if body is None else json.dumps(body).encode(),
                               {"Authorization": 'MediaBrowser Token="%s"' % s["key"], "Accept": "application/json", "Content-Type": "image/jpeg" if image else "application/json"}, method=method)
    try:
        with programs.OPENER.open(r, timeout=timeout) as o:
            b = o.read()
            return json.loads(b) if b else None
    except urllib.error.HTTPError as e:
        with e:
            if e.code in (401, 403):
                raise UserError("Jellyfin did not accept the API key.")
            if 300 <= e.code < 400:
                raise UserError("This address redirects somewhere else. Enter the final address of Jellyfin.")
            if e.code == 503:
                raise UserError("Jellyfin is still starting.")
            raise UserError("Jellyfin was not found at this address." if path == "/System/Info" else "Jellyfin reported an error: code %d" % e.code)
    except ValueError:
        raise UserError("Jellyfin was not found at this address.")
    except (OSError, http.client.HTTPException):
        raise UserError("Jellyfin did not respond at this address.")


def items(s, user, types, **query):
    return call(s, "GET", "/Items", userId=user, includeItemTypes=types, fields="ProviderIds,Path,Settings", enableUserData="false", enableImages="false",
                enableTotalRecordCount="false", collapseBoxSetItems="false", **query)["Items"]


def administrator(s):
    """Jellyfin shows the content of a collection only to a user."""
    l = [u for u in call(s, "GET", "/Users") if u["Policy"].get("IsAdministrator") and not u["Policy"].get("IsDisabled")]
    if not l:
        raise UserError("Jellyfin has no administrator.")
    return max(l, key=lambda u: bool(u["Policy"].get("EnableAllFolders")))["Id"]


def find_titles(s, user, announced=""):
    """{(kind, source, id): item} for everything in the library. Copies that plugins keep for recommendations and announced titles do not count."""
    d = {}
    for x in sorted(items(s, user, "Movie,Series", recursive="true", excludeLocationTypes="Virtual"), key=lambda x: x.get("Path") or ""):
        if re.search(r"[\\/]plugins[\\/]", x.get("Path") or "") or coming.inside(announced, x.get("Path")):
            continue
        kind = "series" if x["Type"] == "Series" else "film"
        for source, i in (x.get("ProviderIds") or {}).items():
            if source.lower() in ("imdb", "tvdb") and i:
                d.setdefault((kind, source.lower(), str(i)), x["Id"])
    return d


def item_of(titles, f, kind):
    return titles.get((kind, "imdb", f["id"])) or (kind == "series" and f.get("tvdb") and titles.get((kind, "tvdb", str(f["tvdb"])))) or None


def save_titles(folder, server, titles):
    with LOCK:
        servers = [s["id"] for s in load(folder)["servers"]]
        d = {k: v for k, v in users.load(folder, "jellyfin-titles.json", {}).items() if k in servers}
        users.save(folder, "jellyfin-titles.json", {**d, server: [[*k, i] for k, i in titles.items()]})


def saved_titles(folder):
    """[(server, titles)] in the order of the servers, as found at the last update."""
    with LOCK:
        servers, d = load(folder)["servers"], users.load(folder, "jellyfin-titles.json", {})
    return [(s, {(k, source, n): i for k, source, n, i in d.get(s["id"], [])}) for s in servers]


def playable(folder, titles):
    """What the page needs for the play button; titles are {id: title with its kind}."""
    l, d = saved_titles(folder), load(folder)
    logo = os.path.join(folder, "play-logo.png")
    return {"name": d["play"]["name"] or (l[0][0]["name"] if l else ""), "logo": "play-logo?%d" % os.path.getmtime(logo) if os.path.exists(logo) else "play.svg",
            "ids": [i for i, f in titles.items() if any(item_of(t, f, f["kind"]) for _, t in l)]}


def play_address(folder, f):
    """The page of the title on the first server that responds and still has it. The servers are asked only now, when someone clicks."""
    for s, titles in saved_titles(folder):
        if i := item_of(titles, f, f["kind"]):
            try:
                x = call(s, "GET", "/Items", ids=i, timeout=4)["Items"][0]
            except (UserError, KeyError, IndexError, TypeError):
                continue
            return "%s/web/#/details?%s" % (load(folder)["play"]["url"] or s["url"], urllib.parse.urlencode({"id": x["Id"], "serverId": x.get("ServerId") or ""}))
    raise UserError("No Jellyfin server that has this title is responding right now.")


def set_play(folder, d):
    name, url, logo = d["name"].strip(), d["url"].strip(), d.get("logo")
    if len(name) > 30:
        raise ValueError
    url = programs.clean_url(url) if url else ""
    if logo:
        b = base64.b64decode(logo, validate=True)
        if not b.startswith(b"\x89PNG\r\n\x1a\n"):
            raise UserError("This picture cannot be used.")
    with LOCK:
        users.save(folder, "jellyfin.json", {**load(folder), "play": {"name": name, "url": url}})
        if logo:
            with open(os.path.join(folder, "play-logo.png"), "wb") as f:
                f.write(b)


def set_coming(folder, d):
    """Turned on only when every server sees the folder. When it is turned off, the path stays, so the libraries can be found and removed."""
    c, on, path = load(folder), d["on"] is True, d["path"].strip()
    if on:
        if not re.match(r"/[^/]|[A-Za-z]:[\\/][^\\/]|\\\\[^\\]", path) or len(path) > 300:
            raise UserError("Enter the full path of the folder, as Jellyfin sees it.")
        path = coming.place(path)
        if c["coming"]["on"] and c["coming"]["path"] != path:
            raise UserError("Turn this off first, then enter the new path.")
        with WORKING:
            coming.write(folder, []) if not c["coming"]["on"] else None
        for s in c["servers"]:
            coming.check(call, s, path)
    with LOCK:
        c = load(folder)
        users.save(folder, "jellyfin.json", {**c, "coming": {"on": on, "path": path if on else c["coming"]["path"]}})


def plain(name):
    """Jellyfin makes a folder from the name, so names that differ only in signs or case would meet in the same one."""
    return re.sub(r"[\W_]+", " ", name).strip().casefold()


def with_names(lists, taken):
    """The name of each list; the second one with the same name gets an addition."""
    used, d = set(taken), []
    for l in lists:
        base = l["name"] if plain(l["name"]) not in taken else "%s (%s)" % (l["name"], MARK)
        options = [base, base + " series"] if l["kind"] == "series" else [base]
        name = next(n for n in options + ["%s %d" % (base, i) for i in range(2, 200)] if plain(n) not in used)
        used.add(plain(name)); d.append((l, name))
    return d


def sort_title(l, name):
    """Hidden in Jellyfin; the sign at the start puts our collections before all others, in the order of the menu."""
    return "!%02d %s" % (l["place"], name)


def parts(l, n=100):
    return [",".join(l[i:i + n]) for i in range(0, len(l), n)]


def update(folder, s, lists):
    """Makes the collections of one server the same as the lists. Returns {id of the list: id of the collection}."""
    user = administrator(s)
    titles = find_titles(s, user, load(folder)["coming"]["path"])
    if not titles:  # for example when the storage is not available; the collections must survive that
        raise UserError("The Jellyfin library is empty, so nothing was changed.")
    save_titles(folder, s["id"], titles)
    state = load_state(folder).get(s["id"], {})
    known = state.get("ids", {})
    by_id = {i: k for k, i in known.items()}
    ours, other = {}, set()
    for x in items(s, user, "BoxSet", recursive="true"):
        mark = (x.get("ProviderIds") or {}).get(MARK) or by_id.get(x["Id"])
        if mark:
            ours.setdefault(mark, []).append(x)
        else:
            other.add(plain(x["Name"]))
    wanted = {}
    for l, name in with_names(lists, other):
        ids = dict.fromkeys(i for f in l["titles"] for k in [f.get("kind", l["kind"])]
                            if (i := item_of(titles, f, k)))
        if ids:
            wanted[l["id"]] = (name, sort_title(l, name), list(ids))
    keep = {}
    for mark, l in ours.items():  # first the removals, so a new collection may take a name that was in use
        for x in l:
            if mark in wanted and mark not in keep and x["Name"] == wanted[mark][0]:
                keep[mark] = x
            else:
                call(s, "DELETE", "/Items/" + x["Id"])
    ids = {k: x["Id"] for k, x in keep.items()}
    remember(folder, s["id"], ids=ids, covers={k: v for k, v in state.get("covers", {}).items() if k in keep})  # a new collection needs its cover again
    for mark, (name, title, new) in wanted.items():
        if mark in keep:
            c, old = ids[mark], [x["Id"] for x in items(s, user, "Movie,Series", parentId=ids[mark])]
        else:
            c, old = call(s, "POST", "/Collections", name=name, isLocked="true")["Id"], []
            ids[mark] = c
            remember(folder, s["id"], ids=ids)
        for method, l in (("POST", [i for i in new if i not in set(old)]), ("DELETE", [i for i in old if i not in set(new)])):
            for p in parts(l):
                call(s, method, "/Collections/%s/Items" % c, ids=p)
        x = keep.get(mark, {})
        if (x.get("ProviderIds") or {}).get(MARK) != mark or x.get("ForcedSortName") != title:
            x = call(s, "GET", "/Items/" + c, userId=user)
            call(s, "POST", "/Items/" + c, {**x, "ProviderIds": {**(x.get("ProviderIds") or {}), MARK: mark}, "ForcedSortName": title})
    return ids


def send_covers(folder, s, lists, ids):
    """Sends only the covers that have changed since the last time, so a cover changed by hand stays until then."""
    for l in lists:
        done, mark = load_state(folder)[s["id"]].get("covers", {}), [ids.get(l["id"]), covers.signature(l)]
        if mark[0] and done.get(l["id"]) != mark and (b := covers.cover(folder, l)):
            call(s, "POST", "/Items/%s/Images/Primary" % mark[0], image=b)
            remember(folder, s["id"], covers={**done, l["id"]: mark})


def update_all(folder, lists):
    with WORKING:
        d = load(folder)
        chosen, soon, problem = [l for l in lists if l["id"] not in d["off"]], d["coming"], ""
        announced = [l for l in chosen if soon["on"] and l["id"] in coming.LISTS]
        if soon["path"]:
            try:
                mark = coming.write(folder, announced)
            except UserError as e:
                problem = str(e)
        if soon["on"]:  # these have libraries of their own
            chosen = [l for l in chosen if l["id"] not in coming.LISTS]
        for s in d["servers"]:
            try:
                ids = update(folder, s, chosen)
                r = {"count": len(ids)}
                if soon["path"] and not problem:
                    r["coming"] = coming.libraries(call, s, soon["path"], announced, load_state(folder).get(s["id"], {}).get("mark") != mark)
                    r["mark"] = mark
                r["error"] = problem
                if d["covers"] and covers.Image:
                    send_covers(folder, s, chosen, ids)
            except covers.Unavailable as e:
                r["error"] = "The collections are updated, but some posters for the covers could not be downloaded (%s). Trying again in an hour." % e
            except UserError as e:
                r = {"error": str(e)}
            except (KeyError, TypeError, AttributeError) as e:
                r = {"error": "Jellyfin sent an unexpected answer (%s)." % type(e).__name__}
            remember(folder, s["id"], time=dt.datetime.now().astimezone().isoformat(timespec="minutes"), **r)
        covers.clean(folder, chosen)


def worker(folder, get_lists, changed):
    """Updates when asked, when the lists change, and once an hour. get_lists returns None while the first lists are still arriving."""
    last, seen = float("-inf"), None
    while True:
        asked = wake.wait(30)
        busy.set()  # before wake is cleared, so the page never sees a gap between the two
        wake.clear()
        try:
            now = changed()
            if load(folder)["servers"] and (asked or now != seen or time.monotonic() - last > EVERY) and (lists := get_lists()) is not None:
                update_all(folder, lists)
                last, seen = time.monotonic(), now
        except Exception as e:  # the thread must survive everything
            print("Jellyfin:", type(e).__name__, e, flush=True)
            last = time.monotonic()
        busy.clear()


def status(folder, lists):
    with LOCK:
        d, state = load(folder), load_state(folder)
    return {"servers": [{**{k: s[k] for k in ("id", "url", "name", "version")}, **{k: v for k, v in state.get(s["id"], {}).items() if k in ("time", "count", "coming", "error")}} for s in d["servers"]],
            "lists": [{"id": l["id"], "kind": l["kind"], "name": l["name"], "on": l["id"] not in d["off"]} for l in lists], "play": d["play"], "coming": d["coming"], "covers": d["covers"], "canDraw": bool(covers.Image), "working": busy.is_set() or wake.is_set()}


def connect(folder, d):
    """Checks the address and key, then saves the server. A saved key is valid only for the address it was entered with."""
    i, key, url = d.get("id") or "", d["key"].strip(), programs.clean_url(d["url"])
    with LOCK:
        old = next((s for s in load(folder)["servers"] if s["id"] == i), None)
    if i and not old:
        raise ValueError
    if not key:
        if not old or old["url"] != url:
            raise UserError("Enter the API key for this address.")
        key = old["key"]
    if not re.fullmatch(r"[A-Za-z0-9-]{1,200}", key):
        raise UserError("The API key is not valid.")
    s = {"id": i or secrets.token_hex(4), "url": url, "key": key}
    o = call(s, "GET", "/System/Info")
    if not isinstance(o, dict) or "Jellyfin" not in str(o.get("ProductName")):
        raise UserError("There is no Jellyfin at this address.")
    administrator(s)
    s.update(name=str(o.get("ServerName") or "Jellyfin")[:60], version=str(o.get("Version") or "")[:20])
    with LOCK:
        c = load(folder)
        others = [x for x in c["servers"] if x["id"] != s["id"]]
        if any(x["url"] == url for x in others):
            raise UserError("This server is already connected.")
        if len(others) >= MAX_SERVERS:
            raise UserError("No more than %d servers can be connected." % MAX_SERVERS)
        c["servers"] = [s if x["id"] == s["id"] else x for x in c["servers"]] if old else others + [s]
        users.save(folder, "jellyfin.json", c)
    wake.set()


def manage(folder, d, lists):
    if d["action"] == "connect":
        connect(folder, d)
    elif d["action"] == "remove":  # the collections stay in Jellyfin
        with WORKING, LOCK:
            c = load(folder)
            c["servers"] = [s for s in c["servers"] if s["id"] != d["id"]]
            users.save(folder, "jellyfin.json", c)
            users.save(folder, "jellyfin-state.json", {k: v for k, v in load_state(folder).items() if k != d["id"]})
    elif d["action"] == "lists":
        if not isinstance(d["off"], list):
            raise ValueError
        with LOCK:
            users.save(folder, "jellyfin.json", {**load(folder), "off": [l["id"] for l in lists if l["id"] in d["off"]]})
        wake.set()
    elif d["action"] == "play":
        set_play(folder, d)
    elif d["action"] == "covers":
        with LOCK:
            users.save(folder, "jellyfin.json", {**load(folder), "covers": d["on"] is True})
        wake.set()
    elif d["action"] == "coming":
        set_coming(folder, d)
        wake.set()
    elif d["action"] == "update":
        wake.set()
    else:
        raise ValueError
