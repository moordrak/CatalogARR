"""Announced titles in Jellyfin: a folder with a placeholder for each one (text and poster, no video), and two libraries that show it.
Everything is written to the folder "coming" in the data folder; Jellyfin has to see that same folder, under any path."""
import datetime as dt, hashlib, http.client, json, os, re, time, urllib.request
from xml.sax.saxutils import escape
import covers
from programs import UserError

LISTS = {"upcoming": ("films", "movies", "movie"), "series-upcoming": ("series", "tvshows", "tvshow")}  # id of the list: folder, type of the library, root of the nfo file
FILES = re.compile(r"(poster\.jpg|movie\.nfo|tvshow\.nfo|.+\.bluray\.disc)(\.new)?")  # nothing else is ever removed
failed = {}  # posters that do not exist, so they are asked for only once a day


def place(path, part=""):
    """The path as Jellyfin sees it."""
    path = path.rstrip("/\\")
    return path + ("\\" if re.match(r"[A-Za-z]:|\\\\", path) else "/") + part if part else path


def inside(path, item):
    return bool(path) and (item or "").startswith(place(path, " ").rstrip(" "))


def put(path, b):
    """True when the content has changed."""
    try:
        with open(path, "rb") as f:
            if f.read() == b:
                return False
    except FileNotFoundError:
        pass
    with open(path + ".new", "wb") as f:
        f.write(b)
    os.chmod(path + ".new", 0o644)
    os.replace(path + ".new", path)
    return True


def folder_name(f):
    title = re.sub(r"\s+", " ", re.sub(r'[\\/:*?"<>|\x00-\x1f\[\]]', " ", f["title"]))[:100].strip(" .")
    return "%s (%s) [imdbid-%s]" % (title or f["id"], f["year"], f["id"])


def text(f, root):
    clean = lambda t: escape(re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", str(t)))
    when = ""
    if f.get("released"):
        d = dt.date.fromisoformat(f["released"][:10])
        when = "%d %s %d" % (d.day, d.strftime("%B"), d.year)
    first = ("Season %s: %s" % (f["season"], when or f["year"]) if f.get("season", 1) != 1 else "Coming %s" % (when or f["year"])) + "."
    rows = [("title", f["title"]), ("year", f["year"]), ("plot", "\n\n".join(filter(None, (first, f.get("description"))))), ("premiered", f.get("released", "")[:10]),
            *(("genre", g) for g in f.get("genres") or [])]
    return ('<?xml version="1.0" encoding="utf-8" standalone="yes"?>\n<%s>\n%s  <uniqueid type="imdb" default="true">%s</uniqueid>\n</%s>\n'
            % (root, "".join("  <%s>%s</%s>\n" % (k, clean(v), k) for k, v in rows if v), f["id"], root)).encode()


def poster(url):
    if time.monotonic() - failed.get(url, float("-inf")) < 72000:
        return None
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (CatalogARR)"}), timeout=20) as o:
            b = o.read(10_000_000)
        if b.startswith((b"\xff\xd8", b"\x89PNG", b"RIFF")):
            return b
    except (OSError, http.client.HTTPException):
        pass
    failed[url] = time.monotonic()


def remove(path):
    """Removes a placeholder, unless someone has put something else in its folder."""
    if all(FILES.fullmatch(n) for n in os.listdir(path)):
        for n in os.listdir(path):
            os.remove(os.path.join(path, n))
        os.rmdir(path)


def write(folder, lists):
    """Makes the folder the same as the lists. Returns a signature that changes together with the content."""
    base, mark = os.path.join(folder, "coming"), hashlib.sha256()
    try:
        for i, (part, _, root) in LISTS.items():
            home = os.path.join(base, part)
            os.makedirs(home, exist_ok=True)
            for p in (base, home):
                if os.stat(p).st_mode & 0o55 != 0o55:
                    os.chmod(p, 0o755)
            have = {g[1]: n for n in sorted(os.listdir(home)) if (g := re.search(r" \[imdbid-(tt\d+)\]$", n))}
            titles = {f["id"]: f for l in lists if l["id"] == i for f in l["titles"] if re.fullmatch(r"tt\d+", f["id"])}
            for k, n in have.items():
                if k not in titles:
                    remove(os.path.join(home, n))
            for k, f in sorted(titles.items()):
                n = have.get(k) or folder_name(f)  # the first name stays, a new one would be a new title for Jellyfin
                path = os.path.join(home, n)
                if not os.path.isdir(path):
                    os.mkdir(path); os.chmod(path, 0o755)
                b = text(f, root)
                put(os.path.join(path, root + ".nfo"), b)
                if root == "movie":
                    put(os.path.join(path, n + ".bluray.disc"), b"<discstub></discstub>\n")
                picture = os.path.join(path, "poster.jpg")
                if not os.path.exists(picture) and (p := poster(covers.address(f))):
                    put(picture, p)
                mark.update(json.dumps([n, hashlib.sha256(b).hexdigest(), os.path.exists(picture)]).encode())
    except OSError as e:
        raise UserError("The folder for announced titles cannot be written (%s)." % type(e).__name__)
    return mark.hexdigest()[:16]


def check(call, s, path):
    """Jellyfin must see the folder that is written here."""
    try:
        seen = {x["Name"] for x in call(s, "GET", "/Environment/DirectoryContents", path=place(path), includeDirectories="true")}
    except UserError:
        seen = set()
    if not {v[0] for v in LISTS.values()} <= seen:
        raise UserError("Jellyfin at %s does not see the folder for announced titles at %s." % (s["url"], place(path)))


def options(path):
    """Only what is written in the folder; nothing is looked up on the internet."""
    none = {"MetadataFetchers": [], "MetadataFetcherOrder": [], "ImageFetchers": [], "ImageFetcherOrder": []}
    return {"LibraryOptions": {"Enabled": True, "EnableRealtimeMonitor": False, "SaveLocalMetadata": False, "EnableInternetProviders": False, "AutomaticallyAddToCollection": False, "MetadataSavers": [],
                               "PathInfos": [{"Path": path}], "TypeOptions": [{"Type": t, **none} for t in ("Movie", "Series", "Season", "Episode")]}}


def ours(call, s, path):
    """{part: library} of the libraries that show only our folder."""
    parts = {place(path, v[0]): v[0] for v in LISTS.values()}
    l = call(s, "GET", "/Library/VirtualFolders")
    return {parts[v["Locations"][0]]: v for v in l if len(v.get("Locations") or []) == 1 and v["Locations"][0] in parts}, l


def libraries(call, s, path, lists, changed):
    """Makes and removes the libraries, and tells Jellyfin to look at them again when the folder has changed."""
    wanted = {LISTS[l["id"]][0]: l for l in lists if l["id"] in LISTS and l["titles"]}
    if wanted:
        check(call, s, path)
    have, everything = ours(call, s, path)
    for part in set(have) - set(wanted):
        call(s, "DELETE", "/Library/VirtualFolders", name=have[part]["Name"], refreshLibrary="false")
    taken, new = {v["Name"].casefold() for v in everything}, [p for p in wanted if p not in have]
    for part in new:
        name = wanted[part]["name"]
        if name.casefold() in taken:
            name += " (CatalogARR)"
        call(s, "POST", "/Library/VirtualFolders", options(place(path, part)), name=name, collectionType=LISTS[wanted[part]["id"]][1], refreshLibrary="false")
    if new or (changed and any(p in have and not have[p].get("ItemId") for p in wanted)) or set(have) - set(wanted):
        call(s, "POST", "/Library/Refresh")
    elif changed:
        for part in wanted:
            call(s, "POST", "/Items/%s/Refresh" % have[part]["ItemId"], metadataRefreshMode="FullRefresh", imageRefreshMode="Default", replaceAllMetadata="true")  # the default one does not read a changed text
    return sum(len({f["id"] for f in l["titles"]}) for l in wanted.values())
