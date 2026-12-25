"""CatalogARR: collects films and series and saves titles.json for the page. It does not talk to Radarr or Sonarr."""
import concurrent.futures as cf, csv, datetime as dt, gzip, io, json, os, re, sys, time, urllib.error, urllib.parse, urllib.request

FOLDER = sys.argv[1] if len(sys.argv) > 1 else "."
OUTPUT, CACHE, LINKS = (os.path.join(FOLDER, i) for i in ("titles.json", "details.json", "links.json"))
IMDB = "https://datasets.imdbws.com/title.%s.tsv.gz"
MDBLIST = "https://mdblist.com/lists/%s/json"
DETAILS = "https://v3-cinemeta.strem.io/meta/%s/%s.json"
TVMAZE = "https://api.tvmaze.com/lookup/shows?imdb=%s"
CRITICS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "critics.json")  # {list: [[rank, IMDb id, title, year, "series" when it is not a film]]}
WIKIDATA = "https://query.wikidata.org/sparql"
POPULAR = {"film": ["linaspurinis/imdb-moviemeter-top-100"], "series": ["linaspurinis/most-popular-shows-top-50", "snoak/trakt-s-trending-shows"]}
ANNOUNCED = {"film": ["snoak/upcoming-movies"], "series": ["snoak/todays-most-popular-shows-on-television-stats", "linaspurinis/best-new-shows", "snoak/latest-tv-shows"]}
KINDS = {"movie": "film", "tvSeries": "series", "tvMiniSeries": "series"}
# known mistakes in the sources: a wrong poster or a wrong TVDB id
FIXES = {"tt0185906": {"poster": "https://static.tvmaze.com/uploads/images/original_untouched/80/201679.jpg"},
            "tt0795176": {"poster": "https://static.tvmaze.com/uploads/images/original_untouched/6/15320.jpg"},
            "tt0088509": {"tvdb": 76666}}
WITH_DETAILS = 1000  # this many top films get a description; all series do, because Sonarr needs their TVDB id
MIN_VOTES, MEAN = 25000, 7.0  # the formula IMDb published for its Top 250


def open_url(url):
    return urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=60)


def rows(name):
    with open_url(IMDB % name) as r, gzip.open(r) as z:
        yield from csv.DictReader(io.TextIOWrapper(z, "utf-8"), delimiter="\t", quoting=csv.QUOTE_NONE)


def weight(f):
    return (f["votes"] * f["rating"] + MIN_VOTES * MEAN) / (f["votes"] + MIN_VOTES)


def load_ranking():
    """All films and series with enough votes, best first, and the ratings of all titles for the other lists."""
    ratings = {r["tconst"]: (float(r["averageRating"]), int(r["numVotes"])) for r in rows("ratings") if int(r["numVotes"]) >= 100}
    d = {"film": [], "series": []}
    for r in rows("basics"):
        o, g = ratings.get(r["tconst"], (0, 0))
        kind = KINDS.get(r["titleType"])
        if g < MIN_VOTES or not kind or (kind == "film" and "Documentary" in r["genres"]):
            continue
        d[kind].append({"id": r["tconst"], "title": r["primaryTitle"], "year": int(r["startYear"]) if r["startYear"].isdigit() else 0,
                         "rating": o, "votes": g, "genres": r["genres"].split(",")})
    for v in d.values():
        v.sort(key=lambda f: -weight(f))
        if len(v) < 250:
            raise ValueError("too few titles")
    return d, ratings


def mdblist(names, kind):
    """Joins the lists in order, without duplicates."""
    f = {}
    for name in names:
        with open_url(MDBLIST % name) as r:
            d = json.load(r)
        for x in sorted(d, key=lambda x: x["rank"]):
            if x.get("imdb_id") and x["mediatype"] == {"film": "movie", "series": "show"}[kind]:
                f.setdefault(x["imdb_id"], {"id": x["imdb_id"], "title": x["title"], "year": x["release_year"] or 0,
                                            **({"tvdb": x["tvdbid"]} if x.get("tvdbid") else {})})
    if not f:
        raise ValueError("the list is empty")
    return list(f.values())


def day(t):
    return dt.datetime.fromisoformat(t).astimezone().date().isoformat()


def premiere(episodes, today):
    """The nearest future first episode of a season: (date, season)."""
    d = [(day(e["released"]), e["season"]) for e in episodes if e.get("released") and e.get("season") and (e.get("episode") or e.get("number")) == 1]
    return min((x for x in d if x[0] > today), default=None)


def fetch_details(kind, i, today, attempt=1):
    try:
        with open_url(DETAILS % ({"film": "movie", "series": "series"}[kind], i)) as r:
            m = json.load(r).get("meta") or {}
        d = {"description": m.get("description") or "", "released": (m.get("released") or "")[:10], "runtime": m.get("runtime") or "", "genres": m.get("genres") or []}
        if kind == "series":
            d.update(tvdb=m.get("tvdb_id"), running=m.get("status") != "Ended", next_season=premiere(m.get("videos") or [], today))
        return i, d
    except Exception:
        if attempt < 3:
            time.sleep(2)
            return fetch_details(kind, i, today, attempt + 1)
        return i, None


def tvdb(i):
    """A second chance for the TVDB id; TVmaze allows 20 requests in 10 seconds."""
    time.sleep(0.6)
    try:
        with open_url(TVMAZE % i) as r:
            return json.load(r)["externals"]["thetvdb"]
    except Exception:
        return None


def wikidata(query):
    """When told there were too many requests, waits as long as asked and tries again."""
    r = urllib.request.Request(WIKIDATA, urllib.parse.urlencode({"query": query}).encode(), {"User-Agent": "CatalogARR/1.0", "Accept": "application/sparql-results+json"})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(r, timeout=90) as o:
                return json.load(o)["results"]["bindings"]
        except urllib.error.HTTPError as e:
            wait = e.headers.get("Retry-After") or ""
            if e.code != 429 or attempt == 2 or int(wait if wait.isdigit() else 65) > 180:
                raise
            time.sleep(int(wait) + 1 if wait.isdigit() else 65)


def language(name):
    """Without the regional variant and the word language: American English is English."""
    name = re.sub(r" languages?$", "", name)
    return re.sub(r"^.+ (?=(English|French|Spanish|Portuguese|German|Arabic)$)", "", name)


def links(items, fresh, known, limit=480):
    """Addresses on Rotten Tomatoes (rt) and Metacritic (mc) and the original languages (lang) by IMDb id. New titles are asked for again, others only once."""
    needed, end = [i for i in dict.fromkeys(items) if "lang" not in known.get(i, {}) or (i in fresh and not all(known[i].get(k) for k in ("rt", "mc", "lang")))], time.monotonic() + limit
    for n in range(0, len(needed), 400):
        if time.monotonic() > end:
            raise TimeoutError("the rest goes next time")
        part = needed[n:n + 400]
        for b in wikidata("SELECT ?i ?rt ?mc ?lang WHERE { VALUES ?i { %s } ?x wdt:P345 ?i . OPTIONAL { ?x wdt:P1258 ?rt } OPTIONAL { ?x wdt:P1712 ?mc } OPTIONAL { ?x wdt:P364 ?l . ?l rdfs:label ?lang . FILTER(LANG(?lang) = 'en') } }" % " ".join('"%s"' % i for i in part)):
            z = known.setdefault(b["i"]["value"], {})
            for k in ("rt", "mc"):
                if k in b:  # when there are several, the shortest is the main page of the title
                    z[k] = min(filter(None, (z.get(k), b[k]["value"])), key=lambda v: (len(v), v))
            if "lang" in b and (name := language(b["lang"]["value"])) not in z.setdefault("lang", []) and name != "no linguistic content":
                z["lang"].append(name)
        for i in part:
            known.setdefault(i, {}).setdefault("lang", [])
        time.sleep(5)


def load(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def save(path, d):
    with open(path + ".new", "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False)
    os.replace(path + ".new", path)


def upcoming(kind, items, today):
    """Films: not out yet. Series: a new series or season with a known date, or a series announced for the coming years."""
    d = []
    for f in {f["id"]: f for f in items}.values():
        if kind == "series" and f.get("next_season"):
            d.append({**f, "released": f["next_season"][0], "season": f["next_season"][1]})
        elif kind == "film" and f.get("released"):
            if f["released"] > today:
                d.append(f)
        elif not f.get("rating") and f["year"] > int(today[:4]):  # without a date only from next year on
            d.append({k: v for k, v in f.items() if k != "released"})
    return sorted(d, key=lambda f: (not f.get("released"), f.get("released") or str(f["year"])))


def main():
    before, errors, today, began = load(OUTPUT), [], dt.date.today().isoformat(), time.monotonic()
    first_run = not before or before.get("partial")

    def log(*a):
        print("%4d s" % (time.monotonic() - began), *a, flush=True)

    def publish(partial):
        """On the first run the page gets what is ready right away, later only the finished lists."""
        if first_run or not partial:
            save(OUTPUT, {"refreshed": dt.datetime.now().astimezone().isoformat(timespec="minutes"), "errors": errors, **({"partial": True} if partial else {}), **output})

    def try_source(name, f, old):
        try:
            return f()
        except Exception as e:
            errors.append("%s: %s" % (name, e))
            return old

    top, ratings = try_source("IMDb", load_ranking, ({v: before.get(v, {}).get("ranked", []) for v in ("film", "series")}, {}))
    saved, output = load(CACHE), {v: {"ranked": top[v], "popular": [], "upcoming": []} for v in ("film", "series")}
    log("ranking")
    publish(True)
    for kind in ("film", "series"):
        old = before.get(kind, {})
        pop = try_source("Popular, " + kind, lambda: mdblist(POPULAR[kind], kind)[:100], old.get("popular", []))
        announced = try_source("Upcoming, " + kind, lambda: mdblist(ANNOUNCED[kind], kind), old.get("upcoming", []))
        # new titles and running series are asked for every time, others only once
        fresh = {f["id"] for f in pop + announced}
        once = {f["id"] for f in (top[kind] if kind == "series" else top[kind][:WITH_DETAILS])}
        needed = fresh | {i for i in once if i not in saved or (kind == "series" and saved[i].get("running", True))}
        with cf.ThreadPoolExecutor(8) as p:
            for i, d in p.map(lambda i: fetch_details(kind, i, today), needed):
                if d:
                    if kind == "series" and not d["tvdb"]:
                        d["tvdb"] = saved.get(i, {}).get("tvdb")
                    saved[i] = d
        for f in top[kind] + pop + announced:
            for k, v in saved.get(f["id"], {}).items():
                if v and not (k in ("genres", "tvdb") and f.get(k)):
                    f[k] = v
            f.update(FIXES.get(f["id"], {}))
            if f["id"] in ratings:
                f["rating"], f["votes"] = ratings[f["id"]]
        future = upcoming(kind, pop + announced + (top[kind] if kind == "series" else []), today)
        released_soon = {f["id"] for f in future if f.get("season", 1) == 1}  # a new season does not remove a series from the popular list
        output[kind] = {"ranked": top[kind], "popular": [f for f in pop if f["id"] not in released_soon], "upcoming": future}
        log(kind, {k: len(v) for k, v in output[kind].items()})
        publish(True)
    critics = {k: [{"rank": m, "id": i, "title": n, "year": g, **({"kind": v[0]} if v else {})} for m, i, n, g, *v in l] for k, l in load(CRITICS).items()}
    with cf.ThreadPoolExecutor(8) as p:
        saved.update((i, d) for i, d in p.map(lambda x: fetch_details(x[1], x[0], today), {(f["id"], f.get("kind", "film")) for l in critics.values() for f in l if f["id"] not in saved}) if d)
    for f in (f for l in critics.values() for f in l):
        f.update({k: v for k, v in saved.get(f["id"], {}).items() if v and k in ("description", "released", "runtime", "genres", "tvdb")})
        if f["id"] in ratings:
            f["rating"], f["votes"] = ratings[f["id"]]
    output["critics"] = critics
    log("critics", {k: len(l) for k, l in critics.items()})
    save(CACHE, saved)
    publish(True)
    # the slow part: these two sites want pauses between the questions
    series = [f for k in ("popular", "ranked") for f in output["series"][k] if not f.get("tvdb")]
    for i in list(dict.fromkeys(f["id"] for f in series))[:150]:
        saved.setdefault(i, {})["tvdb"] = tvdb(i)
    for f in series:
        if saved.get(f["id"], {}).get("tvdb"):
            f["tvdb"] = saved[f["id"]]["tvdb"]
    log("TVDB")
    # first what the page shows, then the rest of the ranking that own lists are made from
    first = [f for v in ("film", "series") for k in ("popular", "upcoming") for f in output[v][k]]
    everything = first + [f for l in critics.values() for f in l] + [f for v in ("film", "series") for f in output[v]["ranked"][:250]] + [f for v in ("film", "series") for f in output[v]["ranked"][250:]]
    known = load(LINKS)
    try:
        links([f["id"] for f in everything], {f["id"] for f in first}, known)
    except Exception as e:  # without an address the icon opens a search, so this is not a list error
        log("Wikidata:", e)
    for f in everything:
        f.update(known.get(f["id"], {}))
    log("links", len({f["id"] for f in everything}), {k: len({f["id"] for f in everything if f.get(k)}) for k in ("rt", "mc", "lang")})
    save(LINKS, known)
    save(CACHE, saved)
    publish(False)
    log("errors", errors)


if __name__ == "__main__":
    main()
