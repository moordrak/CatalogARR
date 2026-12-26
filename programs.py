"""The connection to Radarr and Sonarr: what is already in the library, and adding titles. The address and key are entered in the settings; the key is never sent to the browser."""
import contextlib, http.client, json, os, re, threading, time, unicodedata, urllib.error, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor

NAMES = {"radarr": "Radarr", "sonarr": "Sonarr"}
RESOURCE = {"radarr": "movie", "sonarr": "series"}
FRESH = 60  # seconds a remembered library stays valid
SWITCHES = ("enableRss", "enableAutomaticSearch", "enableInteractiveSearch")  # an indexer with all of them off is not in use
LOCK, SWITCHING = threading.Lock(), threading.Lock()
borrowed = {}  # {(folder, program, indexer id): how many searches need it now}
cached = {}
outcomes = {}  # {(folder, title id): what the search on chosen indexers has brought, None while it runs}


class UserError(Exception):
    """A message the user sees."""


class NoRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a):  # a redirected request would take the key to another address
        return None


OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirects)


def load(folder):
    try:
        with open(os.path.join(folder, "programs.json"), encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return {}


def write(folder, name, p):
    with LOCK:
        d = {k: v for k, v in load(folder).items() if k != name}
        if p:
            d[name] = p
        path = os.path.join(folder, "programs.json")
        with open(os.open(path + ".new", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False)
        os.replace(path + ".new", path)
        cached.pop((folder, name), None)


def reason(e):
    try:
        d = json.load(e)
        d = d[0] if isinstance(d, list) else d
        return str(d.get("errorMessage") or d.get("message") or "")[:200]
    except (ValueError, AttributeError, IndexError, OSError):
        return ""


def ask(name, p, path, body=None, method=None, wait=20, **query):
    n = NAMES[name]
    r = urllib.request.Request(p["url"] + "/api/v3/" + path + ("?" + urllib.parse.urlencode(query) if query else ""), None if body is None else json.dumps(body).encode(),
                               {"X-Api-Key": p["key"], "Accept": "application/json", "Content-Type": "application/json"}, method=method)
    try:
        with OPENER.open(r, timeout=wait) as o:
            return {} if o.status == 204 else json.load(o)  # newer versions answer a removal without content
    except urllib.error.HTTPError as e:
        with e:
            if e.code in (401, 403):
                raise UserError("%s did not accept the API key." % n)
            if 300 <= e.code < 400:
                raise UserError("This address redirects somewhere else. Enter the final address of %s." % n)
            if e.code == 404:
                raise UserError("%s was not found at this address." % n if path == "system/status" else "%s could not find this title." % n)
            raise UserError("%s reported an error: %s" % (n, reason(e) or "code %d" % e.code))
    except ValueError:
        raise UserError("%s was not found at this address." % n)
    except (OSError, http.client.HTTPException):
        raise UserError("%s did not respond at this address." % n)


def options(name, p):
    s = ask(name, p, "system/status")
    if not isinstance(s, dict) or s.get("appName") != NAMES[name]:
        raise UserError("There is no %s at this address." % NAMES[name])
    with ThreadPoolExecutor(3) as x:
        profiles, folders, indexers = x.map(lambda k: ask(name, p, k), ("qualityprofile", "rootfolder", "indexer"))
    if not profiles or not folders:
        raise UserError("%s has no quality profile or root folder yet. Add them there first." % NAMES[name])
    return {"version": s.get("version", ""), "profiles": [{"id": i["id"], "name": i["name"]} for i in profiles], "folders": [m["path"] for m in folders],
            "allIndexers": [{"name": i["name"], "usenet": i.get("protocol") == "usenet"} for i in indexers if any(map(i.get, SWITCHES))]}


def public(p, o=None):
    """What the browser may see: everything but the key."""
    return {**{k: p[k] for k in ("url", "profile", "folder", "search", "indexers") if k in p}, **(o or {})} if p else {}


def status(folder):
    def one(name):
        p = load(folder).get(name)
        if not p:
            return name, {}
        try:
            return name, public(p, options(name, p))
        except UserError as e:
            return name, {**public(p), "error": str(e)}
    with ThreadPoolExecutor(2) as x:
        return dict(x.map(one, NAMES))


def clean_url(t):
    t = t.strip().rstrip("/")
    t = t if "://" in t else "http://" + t
    try:
        u = urllib.parse.urlsplit(t)
        u.port  # an invalid port raises ValueError
    except ValueError:
        raise UserError("This address is not valid.")
    if u.scheme not in ("http", "https") or not u.hostname or u.username is not None or u.query or u.fragment or re.search(r"[^\x21-\x7e]", t):
        raise UserError("This address is not valid. Example: http://192.0.2.10:7878")
    return t


def connect(folder, d):
    """Checks the address and key, then saves them. An empty address disconnects."""
    name = d["program"]
    if name not in NAMES or not all(isinstance(d.get(k, ""), str) for k in ("url", "key", "folder")):
        raise ValueError
    if not d["url"].strip():
        write(folder, name, None)
        return {}
    url, old, key = clean_url(d["url"]), load(folder).get(name, {}), d.get("key", "").strip()
    if not key:  # a saved key is valid only for the address it was entered with
        if old.get("url") != url:
            raise UserError("Enter the API key for this address.")
        key = old["key"]
    if not re.fullmatch(r"[\x21-\x7e]{1,200}", key):
        raise UserError("The API key is not valid.")
    p = {"url": url, "key": key}
    o = options(name, p)
    p["profile"] = d.get("profile") if d.get("profile") in [i["id"] for i in o["profiles"]] else o["profiles"][0]["id"]
    p["folder"] = d.get("folder") if d.get("folder") in o["folders"] else o["folders"][0]
    p["search"] = d.get("search", True) is True
    # by name, because Prowlarr may make them again with another id; none chosen means all
    chosen, known = d.get("indexers", old.get("indexers", [])), {i["name"] for i in o["allIndexers"]} | set(old.get("indexers", []))
    if not isinstance(chosen, list):
        raise ValueError
    p["indexers"] = [i for i in chosen if isinstance(i, str) and i in known]
    write(folder, name, p)
    return public(p, o)


def state_of(name, x):
    if name == "radarr":
        return "have" if x.get("hasFile") else "added"
    s = x.get("statistics") or {}
    return "added" if not s.get("episodeFileCount") else "have" if s.get("percentOfEpisodes", 0) >= 100 else "partial"


def ids_of(name, x):
    return [str(k) for k in ((x.get("imdbId"),) if name == "radarr" else (x.get("imdbId"), x.get("tvdbId"))) if k]


def load_library(folder, name, p):
    with LOCK:
        t, d = cached.get((folder, name), (0, None))
    if d is None or time.monotonic() - t > FRESH:
        d = {k: state_of(name, x) for x in ask(name, p, RESOURCE[name]) for k in ids_of(name, x)}
        with LOCK:
            cached[folder, name] = (time.monotonic(), d)
    return d


def library(folder):
    """For each connected program {id: state} or an error."""
    d = load(folder)

    def one(name):
        try:
            return name, {"titles": load_library(folder, name, d[name])}
        except UserError as e:
            return name, {"titles": {}, "error": str(e)}
    with ThreadPoolExecutor(2) as x:
        return dict(x.map(one, [i for i in NAMES if i in d]))


def program_for(kind):
    return "sonarr" if kind == "series" else "radarr"


def tag_label(user):
    """Radarr and Sonarr accept only plain lowercase letters, digits and hyphens in a tag."""
    t = unicodedata.normalize("NFKD", user.lower().replace("đ", "d")).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", t).strip("-") or "user"


def user_tags(name, p, users):
    existing = {t["label"].lower(): t["id"] for t in ask(name, p, "tag")}
    return [existing[o] if o in existing else ask(name, p, "tag", {"label": o})["id"] for o in dict.fromkeys(map(tag_label, users))]


@contextlib.contextmanager
def interactive(folder, name, p):
    """The programs list releases only from indexers with Interactive Search on. The chosen ones that have it off get it for the time of the search."""
    def switch(ids, on):
        if ids:
            ask(name, p, "indexer/bulk", {"ids": ids, "enableInteractiveSearch": on}, "PUT")
    with SWITCHING:
        mine = [i["id"] for i in ask(name, p, "indexer") if i["name"] in p["indexers"] and any(map(i.get, SWITCHES)) and (not i.get("enableInteractiveSearch") or (folder, name, i["id"]) in borrowed)]
        switch([i for i in mine if (folder, name, i) not in borrowed], True)
        for i in mine:
            borrowed[folder, name, i] = borrowed.get((folder, name, i), 0) + 1
    try:
        yield
    finally:
        with SWITCHING:
            for i in mine:
                borrowed[folder, name, i] -= 1
            free = [i for i in mine if not borrowed[folder, name, i]]
            for i in free:
                del borrowed[folder, name, i]
            try:
                switch(free, False)
            except UserError as e:  # the download itself is not affected
                print("Interactive Search stayed on:", e, flush=True)


def releases(name, p, **query):
    """What the program found on the chosen indexers and would accept, best first."""
    l = ask(name, p, "release", wait=180, **query)
    return sorted((r for r in l if r.get("indexer") in p["indexers"] and not r.get("rejected") and r.get("downloadAllowed", True)), key=lambda r: r.get("releaseWeight", 0))


def grab(name, p, r):
    ask(name, p, "release", {"guid": r["guid"], "indexerId": r["indexerId"]}, wait=60)


def search_film(p, x, names):
    text = "%s: nothing suitable on %s. Radarr keeps following the film." % (x["title"], names)
    for r in releases("radarr", p, movieId=x["id"])[:3]:
        try:
            grab("radarr", p, r)
            return "%s is downloading from %s" % (x["title"], r["indexer"])
        except UserError as e:
            text = "%s: %s" % (x["title"], e)
    return text


def missing_episodes(p, x):
    """{season: numbers of aired episodes without a file}. Sonarr fetches the episodes of a new series in the background, so this waits for them."""
    before = []
    for _ in range(40):
        l = ask("sonarr", p, "episode", seriesId=x["id"])
        if l and len(l) == len(before) and not ask("sonarr", p, "series/%d" % x["id"]).get("addOptions"):
            break
        before = l
        time.sleep(3)
    now, d = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), {}
    for e in l:
        if e["seasonNumber"] and e.get("monitored", True) and not e.get("hasFile") and (e.get("airDateUtc") or "9") <= now:
            d.setdefault(e["seasonNumber"], {})[e["episodeNumber"]] = e["id"]
    return d


def search_series(p, x, names):
    """Season by season, like Sonarr itself: a release is taken when it brings something missing and nothing that is already taken."""
    seasons, got, used, problem = missing_episodes(p, x), 0, [], ""
    if not seasons:
        return "%s: no aired episodes are missing. Sonarr keeps following the series." % x["title"]
    for season, wanted in sorted(seasons.items()):
        taken, failed = set(), 0
        try:
            found = releases("sonarr", p, **({"episodeId": next(iter(wanted.values()))} if len(wanted) == 1 else {"seriesId": x["id"], "seasonNumber": season}))
        except UserError as e:  # the other seasons may still work
            problem = " %s" % e
            continue
        for r in found:
            brings = set(r.get("mappedEpisodeNumbers") or [])
            if r.get("mappedSeasonNumber") != season or not brings & set(wanted) or brings & taken:
                continue
            try:
                grab("sonarr", p, r)
            except UserError as e:
                problem, failed = " %s" % e, failed + 1
                if failed == 5:
                    break
                continue
            taken |= brings
            used += [r["indexer"]] if r["indexer"] not in used else []
        got += len(taken & set(wanted))
    total = sum(map(len, seasons.values()))
    if not got:
        return "%s: nothing suitable on %s. Sonarr keeps following the series.%s" % (x["title"], names, problem)
    return "%s: %s downloading from %s" % (x["title"], "all %d episodes are" % total if got == total else "%d of %d episodes are" % (got, total), " and ".join(used))


def search_chosen(folder, name, i, p, x):
    """The programs cannot be told which indexers to use when they search by themselves, so this asks for all releases and hands back the best allowed ones from the chosen indexers."""
    names = " or ".join(p["indexers"])
    try:
        time.sleep(3)  # the program first fetches the other names of the title
        with interactive(folder, name, p):
            text = (search_film if name == "radarr" else search_series)(p, x, names)
    except Exception as e:  # the page is waiting for an answer
        text = "%s: the search on %s did not work. %s" % (x["title"], names, e if isinstance(e, UserError) else "")
    with LOCK:
        outcomes[folder, i] = text


def outcome(folder, i):
    with LOCK:
        if (folder, i) not in outcomes:
            return {}
        text = outcomes[folder, i]
        return {"searching": True} if text is None else {"text": text}


def add(folder, f, kind, users):
    name = program_for(kind)
    p = load(folder).get(name)
    if not p:
        raise UserError("%s is not connected. Open Settings." % NAMES[name])
    if name == "radarr":
        x = ask(name, p, "movie/lookup/imdb", imdbId=f["id"])
        found = isinstance(x, dict) and x.get("imdbId") == f["id"] and x.get("tmdbId")
    else:
        l = ask(name, p, "series/lookup", term="tvdb:%s" % f["tvdb"] if f.get("tvdb") else "imdb:" + f["id"])
        x = next((s for s in l if s.get("tvdbId") and (str(s["tvdbId"]) == str(f["tvdb"]) if f.get("tvdb") else s.get("imdbId") == f["id"])), None)
        found = x
    if not found:
        raise UserError("%s could not find this title." % NAMES[name])
    if not x.get("id"):
        new = {k: v for k, v in x.items() if k not in ("id", "path")}
        new.update(qualityProfileId=p["profile"], rootFolderPath=p["folder"], monitored=True, tags=user_tags(name, p, users))
        chosen = p["search"] and p.get("indexers")
        if name == "radarr":
            new.update(minimumAvailability="released", addOptions={"searchForMovie": p["search"] and not chosen})
        else:
            new.update(seasonFolder=True, addOptions={"monitor": "all", "searchForMissingEpisodes": p["search"] and not chosen})
        x = ask(name, p, RESOURCE[name], new)
        if chosen:
            out = name == "sonarr" or x.get("isAvailable", True)
            with LOCK:
                if len(outcomes) > 500:
                    outcomes.clear()
                outcomes[folder, f["id"]] = None if out else "%s is not released yet, so there was no search. Radarr keeps following it." % f["title"]
            if out:
                threading.Thread(target=search_chosen, args=(folder, name, f["id"], p, {"title": f["title"], **x}), daemon=True).start()
    s = state_of(name, x)
    with LOCK:
        if (folder, name) in cached:
            cached[folder, name][1].update(dict.fromkeys([f["id"], *ids_of(name, x)], s))
    return {"state": s}


# Import lists: Radarr and Sonarr read a list of this page by themselves and add what is on it.
IMPORTS = {"radarr": ("StevenLuImport", "link"), "sonarr": ("CustomImport", "baseUrl")}
HARMLESS = ("disabled", "logOnly")  # with any other level the program removes or stops following titles that are on no list


def list_path(x):
    """The address of our list without the server, so a list entered by hand or under another name of this server is recognised too."""
    implementation, field = IMPORTS["radarr" if x.get("implementation") == IMPORTS["radarr"][0] else "sonarr"]
    if x.get("implementation") != implementation:
        return None
    url = next((f.get("value") for f in x["fields"] if f["name"] == field), None) or ""
    m = re.search(r"/list/(?:[0-9a-f]{32}/)?[a-z0-9-]+\.json$", url)
    return m and m[0]


def synced(folder):
    """For each connected program {path of the list: its import list} or an error."""
    d = load(folder)

    def one(name):
        try:
            return name, {"lists": {t: {"on": bool(x.get("enabled", True) and x.get("enableAuto", x.get("enableAutomaticAdd")))} for x in ask(name, d[name], "importlist") if (t := list_path(x))}}
        except UserError as e:
            return name, {"lists": {}, "error": str(e)}
    with ThreadPoolExecutor(2) as x:
        return dict(x.map(one, [i for i in NAMES if i in d]))


def sync(folder, kind, path, title, user, d):
    """Adds the list as an import list, or changes the one that is already there, and starts the first reading."""
    name = program_for(kind)
    p, (implementation, field) = load(folder).get(name), IMPORTS[name]
    if not p:
        raise UserError("%s is not connected. Open Settings." % NAMES[name])
    url, search = clean_url(d["address"]) + path, d["search"] is True
    o = options(name, p)
    if d["profile"] not in [i["id"] for i in o["profiles"]] or d["folder"] not in o["folders"]:
        raise UserError("Choose a quality profile and a folder.")
    if ask(name, p, "config/importlist").get("listSyncLevel", "disabled") not in HARMLESS:
        raise UserError("%s is set to clean its library: it would remove or stop following everything that is on no list. Turn off Clean Library Level under Settings, %s first." % (NAMES[name], "Lists" if name == "radarr" else "Import Lists"))
    existing = ask(name, p, "importlist")
    old = next((x for x in existing if list_path(x) == path), None)
    x = old or next((s for s in ask(name, p, "importlist/schema") if s["implementation"] == implementation), None)
    if not x:
        raise UserError("This version of %s cannot read our lists." % NAMES[name])
    if not old:
        base, taken = "CatalogARR: " + title, {e["name"].casefold() for e in existing}
        x = {**{k: v for k, v in x.items() if k not in ("id", "presets")}, "name": next(n for n in [base] + ["%s %d" % (base, i) for i in range(2, 99)] if n.casefold() not in taken), "tags": user_tags(name, p, [user])}
    x = {**x, "fields": [{**f, "value": url} if f["name"] == field else f for f in x["fields"]], "qualityProfileId": d["profile"], "rootFolderPath": d["folder"]}
    if name == "radarr":
        x.update(enabled=True, enableAuto=True, searchOnAdd=search, monitor="movieOnly", minimumAvailability="released")
    else:
        x.update(enableAutomaticAdd=True, searchForMissingEpisodes=search, shouldMonitor="all", monitorNewItems="all", seriesType="standard", seasonFolder=True)
    x = ask(name, p, "importlist/%d" % old["id"], x, "PUT") if old else ask(name, p, "importlist", x)
    try:
        ask(name, p, "command", {"name": "ImportListSync", "definitionId": x["id"]})
    except UserError:  # it will be read at the next regular time
        pass


def stop_sync(folder, kind, path):
    """The titles that are already there stay."""
    name = program_for(kind)
    if p := load(folder).get(name):
        for x in ask(name, p, "importlist"):
            if list_path(x) == path:
                ask(name, p, "importlist/%d" % x["id"], method="DELETE")
