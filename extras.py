"""What the cinema theme shows about a title besides the lists: the people in billing order with photos, critic scores, and viewer ratings of series.
Scores and photos come from Wikidata and TVmaze. They are asked for in the background, in groups and with pauses, and kept in a small database."""
import json, os, sqlite3, threading, time, urllib.error, urllib.parse
from contextlib import closing
import refresh, search

DB = "extras.db"
AGAIN = 30 * 86400  # seconds: scores change, so they are asked for again after a month, photos after three
ACTORS, CREW, PART = 6, 2, 400
TOMATOES, METACRITIC = "Q105584", "Q150248"
queue, wake, LOCK = {}, threading.Event(), threading.Lock()


def connect(folder):
    d = sqlite3.connect(os.path.join(folder, DB), timeout=30)
    d.execute("CREATE TABLE IF NOT EXISTS titles (id INTEGER PRIMARY KEY, rt INTEGER, mc INTEGER, rt_page TEXT, mc_page TEXT, viewers REAL, viewers_page TEXT, asked INTEGER)")
    d.execute("CREATE TABLE IF NOT EXISTS photos (person INTEGER PRIMARY KEY, photo TEXT, asked INTEGER)")
    return d


def crew(folder, i):
    """The people of a title by role, in the order of the credits."""
    r = {}
    for role, person, name in search.people_of(folder, i):
        r.setdefault(role, []).append((person, name))
    return {"cast": r.get("actor", [])[:ACTORS], "director": r.get("director", [])[:CREW], "writer": r.get("writer", [])[:CREW]}


def about(folder, i, kind):
    """What is known right now. When something is missing, it goes to the front of the queue and the page asks again a little later."""
    n, people = int(i[2:]), crew(folder, int(i[2:]))
    with closing(connect(folder)) as d:
        t = d.execute("SELECT rt, mc, rt_page, mc_page, viewers, viewers_page FROM titles WHERE id = ?", (n,)).fetchone()
        photos = {p: d.execute("SELECT photo FROM photos WHERE person = ?", (p,)).fetchone() for p, _ in people["cast"]}
    pending = t is None or None in photos.values()
    if pending:
        with LOCK:
            if len(queue) < 1000:
                queue[n] = kind
        wake.set()
    person = lambda p, name: {"id": "nm%07d" % p, "name": name}
    return {"cast": [{**person(p, name), "photo": (photos[p] or ("",))[0]} for p, name in people["cast"]], **{k: [person(*x) for x in people[k]] for k in ("director", "writer")},
            **dict(zip(("rt", "mc", "rtPage", "mcPage", "viewers", "viewersPage"), t or [None] * 6)), "pending": pending}


def scores(folder, titles):
    """The critic scores and the viewer ratings of several titles, {number: kind}, for the cards of a search. Those not asked for yet are left out and go into the queue."""
    with closing(connect(folder)) as d:
        known = {i: s for i, *s in d.execute("SELECT id, rt, mc, viewers FROM titles WHERE id IN (%s)" % ",".join("?" * len(titles)), list(titles))}
    if missing := {i: kind for i, kind in titles.items() if i not in known}:
        with LOCK:
            if len(queue) < 1000:
                queue.update(missing)
        wake.set()
    return {"tt%07d" % i: s for i, s in known.items()}


def newest(answers, site, end):
    """The latest score of one site as a whole number; they also publish averages in other forms, which are left out."""
    l = [(b.get("t", {}).get("value", ""), v[:-len(end)]) for b in answers if b["by"]["value"].endswith("/" + site) and (v := b["s"]["value"].strip()).endswith(end) and v[:-len(end)].isdigit()]
    return next((n for _, s in sorted(l, reverse=True) if 0 <= (n := int(s)) <= 100), None)


def ask_scores(ids):
    found = {i: {"scores": [], "rt": [], "mc": []} for i in ids}
    for b in refresh.wikidata("SELECT ?i ?by ?s ?t ?rt ?mc WHERE { VALUES ?i { %s } ?x wdt:P345 ?i . { VALUES ?by { wd:%s wd:%s } ?x p:P444 ?r . ?r ps:P444 ?s ; pq:P447 ?by . OPTIONAL { ?r pq:P585 ?t } } UNION { ?x wdt:P1258 ?rt } UNION { ?x wdt:P1712 ?mc } }" % (
            " ".join('"tt%07d"' % i for i in ids), TOMATOES, METACRITIC)):
        f = found[int(b["i"]["value"][2:])]
        if "by" in b:
            f["scores"].append(b)
        for k in ("rt", "mc"):
            if k in b:
                f[k].append(b[k]["value"])
    shortest = lambda l: min(l, key=lambda v: (len(v), v), default="")  # the main page of the title
    return {i: (newest(f["scores"], TOMATOES, "%"), newest(f["scores"], METACRITIC, "/100"), shortest(f["rt"]), shortest(f["mc"])) for i, f in found.items()}


def ask_viewers(i):
    """The rating of a series and its page on TVmaze, which allows 20 requests in 10 seconds."""
    time.sleep(0.6)
    try:
        with refresh.open_url(refresh.TVMAZE % ("tt%07d" % i)) as r:
            d = json.load(r)
        page = d.get("url") or ""
        return (d.get("rating") or {}).get("average"), page if page.startswith("https://www.tvmaze.com/") else ""
    except urllib.error.HTTPError as e:
        if e.code != 404:
            raise
        return None, ""


def ask_photos(people):
    found = dict.fromkeys(people, "")
    for b in refresh.wikidata("SELECT ?i ?p WHERE { VALUES ?i { %s } ?x wdt:P345 ?i ; wdt:P18 ?p }" % " ".join('"nm%07d"' % p for p in people)):
        name = urllib.parse.unquote(b["p"]["value"].rsplit("/", 1)[-1])  # the name of the file on Wikimedia Commons
        found[int(b["i"]["value"][2:])] = min(filter(None, (found[int(b["i"]["value"][2:])], name)))
    return found


def fetch(folder, titles):
    """titles: {number: kind}"""
    now = int(time.time())
    with closing(connect(folder)) as d:
        fresh = lambda table, key, age: {x for x, in d.execute("SELECT %s FROM %s WHERE asked > ?" % (key, table), (now - age,))}
        if ids := [i for i in titles if i not in fresh("titles", "id", AGAIN)]:
            scores = ask_scores(ids)
            for i in ids:
                viewers = ask_viewers(i) if titles[i] == "series" else (None, "")
                d.execute("INSERT OR REPLACE INTO titles VALUES (?, ?, ?, ?, ?, ?, ?, ?)", (i, *scores[i], *viewers, now))
                d.commit()  # each on its own, so the page never waits for a long write
        known = fresh("photos", "person", 3 * AGAIN)
        people = [p for p in dict.fromkeys(p for i in titles for p, _ in crew(folder, i)["cast"]) if p not in known]
        for n in range(0, len(people), PART):
            if n or ids:
                time.sleep(2)
            d.executemany("INSERT OR REPLACE INTO photos VALUES (?, ?, ?)", [(p, photo, now) for p, photo in ask_photos(people[n:n + PART]).items()])
            d.commit()


def outdated(folder, titles):
    """Titles from the lists with something missing or old."""
    now = int(time.time())
    with closing(connect(folder)) as d:
        fresh = {i for i, in d.execute("SELECT id FROM titles WHERE asked > ?", (now - AGAIN,))}
        photos = {p for p, in d.execute("SELECT person FROM photos WHERE asked > ?", (now - 3 * AGAIN,))}
    return [i for i in titles if i not in fresh or any(p not in photos for p, _ in crew(folder, i)["cast"])]


def worker(folder, titles, changed):
    """First what someone is looking at right now, then slowly everything on the lists."""
    seen, waiting, checked = None, {}, 0
    while True:
        try:
            with LOCK:
                part = dict(queue)
                queue.clear()
                wake.clear()
            if not part:
                if (now := changed()) != seen or time.time() - checked > 86400:
                    all_titles = titles()
                    waiting, seen, checked = {i: all_titles[i] for i in outdated(folder, all_titles)}, now, time.time()
                n = 0
                for i in list(waiting)[:100]:  # few series at once, because they are asked for one by one and someone may be waiting
                    n += waiting[i] == "series"
                    if n > 10:
                        break
                    part[i] = waiting.pop(i)
            if part:
                fetch(folder, part)
            wake.wait(4 if waiting else 30)
            time.sleep(1)  # so that a quick walk through the list becomes one question
        except Exception as e:  # the thread must survive everything
            print("Extras:", type(e).__name__, e, flush=True)
            seen = None
            time.sleep(300)
