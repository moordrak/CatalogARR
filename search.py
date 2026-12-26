"""Search in all films and series: a small database made once a week from the IMDb datasets, and the languages and countries from Wikidata.
The big files are read while they download and never saved; only films and series with enough votes stay."""
import functools, gzip, http.client, os, re, sqlite3, sys, time, unicodedata
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import refresh

DATASETS = "https://datasets.imdbws.com/%s.tsv.gz"
KINDS = {**refresh.KINDS, "tvMovie": "film"}
ROLES = {"actress": "actor", **{r: r for r in ("actor", "director", "writer", "producer", "composer", "cinematographer")}}
FORMS = {"film": ("movie", "tvMovie"), "series": ("tvSeries", "tvMiniSeries")}
VOTES, USUAL_VOTES = 100, 1000  # titles with fewer votes than the first are not kept, the second is used when nothing else is chosen
EVERY, AGAIN, ASK_AGAIN = 6.5 * 86400, 20 * 3600, 60 * 86400  # seconds: a new database once a week, after a failure the next day; unknown languages again in two months
VERSION = 2  # of the database; an older one is made again
DB, TRIED, ORIGINS, DETAILS = "imdb.db", "imdb.tried", "origins.db", "search-details.json"
SHOWN = ("poster", "description", "released", "runtime", "tvdb", "lang", "rt", "mc")
WEIGHT = "(votes * rating + %d * %f) / (votes + %d)" % (refresh.MIN_VOTES, refresh.MEAN, refresh.MIN_VOTES)
ORDERS = {"rating": WEIGHT + " DESC", "votes": "votes DESC", "year": "year DESC, votes DESC", "oldest": "year, votes DESC"}
COLUMNS = ("kind", "title", "year", "genres", "rating", "votes")


def plain(name):
    """Lowercase words without accents, so Penelope finds Penélope."""
    t = unicodedata.normalize("NFKD", name.lower().translate(str.maketrans("đłøı", "dloi"))).encode("ascii", "ignore").decode()
    return " ".join(re.findall(r"[a-z0-9]+", t.replace("'", "")))


def lines(name):
    """Rows as lists of bytes, without the header; much faster than the csv module, and these files have no quoting."""
    with refresh.open_url(DATASETS % name) as r, gzip.open(r) as z:
        next(z)
        for line in z:
            yield line.rstrip(b"\n").split(b"\t")


def number(b):
    return int(b) if b.isdigit() else 0


def build(path):
    roles = {k.encode(): v for k, v in ROLES.items()}
    with closing(sqlite3.connect(path)) as d:
        d.executescript("""PRAGMA journal_mode = OFF; PRAGMA synchronous = OFF; PRAGMA cache_size = -48000;
            CREATE TABLE titles (id INTEGER PRIMARY KEY, kind TEXT, form TEXT, title TEXT, year INTEGER, minutes INTEGER, genres TEXT, rating REAL, votes INTEGER);
            CREATE TABLE roles (person INTEGER, work INTEGER, role TEXT, place INTEGER, PRIMARY KEY (person, work, role)) WITHOUT ROWID;
            CREATE TABLE people (id INTEGER PRIMARY KEY, name TEXT, plain TEXT, born INTEGER, votes INTEGER);""")
        ratings = {int(i[2:]): (float(o), int(g)) for i, o, g in lines("title.ratings") if int(g) >= VOTES}
        d.executemany("INSERT INTO titles VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", (
            (i, KINDS[r[1].decode()], r[1].decode(), r[2].decode(), number(r[5]), number(r[7]), "" if r[8] == rb"\N" else r[8].decode(), *ratings[i])
            for r in lines("title.basics") if r[1].decode() in KINDS and r[4] != b"1" and (i := int(r[0][2:])) in ratings))
        del ratings
        d.execute("CREATE INDEX by_votes ON titles (kind, votes)")
        kept = {i for i, in d.execute("SELECT id FROM titles")}
        d.executemany("INSERT OR IGNORE INTO roles VALUES (?, ?, ?, ?)", (
            (int(r[2][2:]), i, roles[r[3]], number(r[1])) for r in lines("title.principals") if r[3] in roles and (i := int(r[0][2:])) in kept))
        d.execute("CREATE INDEX by_work ON roles (work)")
        kept = {i for i, in d.execute("SELECT DISTINCT person FROM roles")}
        d.executemany("INSERT INTO people VALUES (?, ?, ?, ?, 0)", (
            (i, name, " " + plain(name), number(r[2])) for r in lines("name.basics") if (i := int(r[0][2:])) in kept and (name := r[1].decode())))
        d.execute("UPDATE people SET votes = (SELECT SUM(votes) FROM titles WHERE id IN (SELECT work FROM roles WHERE person = people.id))")
        d.execute("PRAGMA user_version = %d" % VERSION)
        d.commit()
        return [d.execute("SELECT COUNT(*) FROM " + t).fetchone()[0] for t in ("titles", "roles", "people")]


def age(path):
    return time.time() - os.path.getmtime(path) if os.path.exists(path) else float("inf")


def version(folder):
    return (ask(folder, "PRAGMA user_version") or [(0,)])[0][0]


def renew(folder):
    path, tried = os.path.join(folder, DB), os.path.join(folder, TRIED)
    if (age(path) < EVERY and version(folder) == VERSION) or age(tried) < AGAIN:
        return
    with open(tried, "w"):
        pass
    try:
        if os.path.exists(path + ".new"):
            os.remove(path + ".new")
        n = build(path + ".new")
        if n[2] < 1000:
            raise ValueError("too few names")
        os.replace(path + ".new", path)
        print("search:", *n, flush=True)
    finally:
        if os.path.exists(path + ".new"):
            os.remove(path + ".new")


def fill_origins(folder, limit=1800, part=400):
    """Original languages and countries of the titles with enough votes, the best known first. What does not fit in the time goes the next day."""
    end = time.monotonic() + limit
    if not os.path.exists(os.path.join(folder, DB)):
        return
    with closing(sqlite3.connect(os.path.join(folder, ORIGINS), timeout=30)) as d:
        d.execute("CREATE TABLE IF NOT EXISTS origins (id INTEGER PRIMARY KEY, languages TEXT, countries TEXT, asked INTEGER)")
        d.commit()
        known = {i for i, in d.execute("SELECT id FROM origins WHERE languages != '' OR countries != '' OR asked > ?", (time.time() - ASK_AGAIN,))}
        needed = [i for i, in ask(folder, "SELECT id FROM titles WHERE votes >= ? ORDER BY votes DESC", USUAL_VOTES) if i not in known]
        failed = 0
        for n in range(0, len(needed), part):
            if time.monotonic() > end or failed == 5:
                break
            l = needed[n:n + part]
            found = {i: (set(), set()) for i in l}
            label = "?%s rdfs:label ?%s . FILTER(LANG(?%s) = 'en')"
            try:
                answer = refresh.wikidata("SELECT DISTINCT ?i ?language ?country WHERE { VALUES ?i { %s } ?x wdt:P345 ?i . { ?x wdt:P364 ?l . %s } UNION { ?x wdt:P495 ?c . %s } }" % (
                    " ".join('"tt%07d"' % i for i in l), label % ("l", "language", "language"), label % ("c", "country", "country")))
            except (OSError, ValueError, http.client.HTTPException) as e:  # a broken connection; this part goes the next day
                failed += 1
                print("Wikidata:", type(e).__name__, e, flush=True)
                time.sleep(30)
                continue
            failed = 0
            for b in answer:
                languages, countries = found[int(b["i"]["value"][2:])]
                if "language" in b and (name := refresh.language(b["language"]["value"])) != "no linguistic content":
                    languages.add(name)
                if "country" in b:
                    countries.add(b["country"]["value"])
            joined = lambda s: "|%s|" % "|".join(sorted(s)) if s else ""
            d.executemany("INSERT OR REPLACE INTO origins VALUES (?, ?, ?, ?)", [(i, joined(a), joined(b), int(time.time())) for i, (a, b) in found.items()])
            d.commit()
            time.sleep(5)
        done = {i for i, in d.execute("SELECT id FROM origins")}
        print("origins:", len(done), "missing:", sum(i not in done for i in needed), flush=True)


def ask(folder, query, *values):
    """None while there is no database yet."""
    path, origins = (os.path.join(folder, n) for n in (DB, ORIGINS))
    if not os.path.exists(path):
        return None
    uri = lambda p: "file:%s?mode=ro" % p.replace("%", "%25").replace("?", "%3f").replace("#", "%23")
    with closing(sqlite3.connect(uri(path), uri=True, timeout=10)) as d:
        if "origins" in query:
            if not os.path.exists(origins):
                return []
            d.execute("ATTACH ? AS o", (uri(origins),))
        return d.execute(query, values).fetchall()


def stamp(folder):
    return tuple(os.path.getmtime(p) if os.path.exists(p := os.path.join(folder, n)) else 0 for n in (DB, ORIGINS))


def people(folder, text, limit=12):
    """People whose name has words that start like this, the best known first. None while there is no database yet."""
    words = plain(text[:100]).split()[:6]
    if sum(map(len, words)) < 2:
        return []
    l = ask(folder, "SELECT id, name, born FROM people WHERE %s ORDER BY votes DESC LIMIT ?" % " AND ".join(["plain LIKE ?"] * len(words)), *("%% %s%%" % w for w in words), limit)
    if l is None:
        return None
    return described(folder, l)


def person(folder, i):
    """One person by number, as in people()."""
    return described(folder, ask(folder, "SELECT id, name, born FROM people WHERE id = ?", i) or [])


def described(folder, l):
    d = []
    for i, name, born in l:
        t = ask(folder, "SELECT title, kind, role FROM roles JOIN titles ON titles.id = work WHERE person = ? AND votes >= ? ORDER BY votes DESC", i, USUAL_VOTES)
        if t:
            count = {}
            for _, kind, role in t:
                count.setdefault(role, {"film": 0, "series": 0})[kind] += 1
            d.append({"id": "nm%07d" % i, "name": name, "born": born, "known": list(dict.fromkeys(x[0] for x in t))[:3], "roles": dict(sorted(count.items(), key=lambda x: -sum(x[1].values())))})
    return d


def people_of(folder, i):
    """(role, person, name) of a title in the order of the credits; nothing while the database is missing or old."""
    return ask(folder, "SELECT role, person, name FROM roles JOIN people ON people.id = person WHERE work = ? ORDER BY place", i) if version(folder) == VERSION else []


def whole(v, low, high):
    if v in (None, "", 0):
        return None
    if type(v) is not int or not low <= v <= high:
        raise ValueError
    return v


def clean(d, kind):
    """The part of a search that a list keeps besides its genre and years: the person and the filters."""
    person, rating = d.get("person") or None, d.get("rating") or None
    if person:
        if not re.fullmatch(r"nm\d{7,10}", person["id"]) or person.get("role", "") not in ("", *ROLES.values()) or not 0 < len(person["name"]) <= 120:
            raise ValueError
        person = {"id": person["id"], "name": person["name"], "role": person.get("role", "")}
    if rating is not None and (type(rating) not in (int, float) or not 0 < rating <= 10):
        raise ValueError
    r = {"title": " ".join(str(d.get("title") or "").split()), "person": person, "form": d.get("form") or "", "rating": rating, "votes": whole(d.get("votes"), VOTES, 10_000_000), "shortest": whole(d.get("shortest"), 1, 10_000), "longest": whole(d.get("longest"), 1, 10_000),
         "language": d.get("language") or "", "country": d.get("country") or ""}
    if (r["form"] and r["form"] not in FORMS[kind]) or any(not isinstance(r[k], str) or len(r[k]) > 60 for k in ("language", "country")) or len(r["title"]) > 100 or (r["shortest"] and r["longest"] and r["shortest"] > r["longest"]):
        raise ValueError
    return {k: v for k, v in r.items() if v}


@functools.lru_cache(200)
def rows(folder, version, count, sort, *conditions):
    where, values = zip(*conditions)
    join = " JOIN origins USING (id)" if any(w.startswith(("languages", "countries")) for w in where) else ""
    return tuple(ask(folder, "SELECT id, %s, COUNT(*) OVER () FROM titles%s WHERE %s ORDER BY %s LIMIT ?" % (", ".join(COLUMNS), join, " AND ".join(where), ORDERS[sort]), *(v for l in values for v in l), count) or ())


def as_title(i, l):
    f = {"id": "tt%07d" % i, **dict(zip(COLUMNS, l))}
    return {**f, "genres": [g for g in f["genres"].split(",") if g]}


def find(folder, l):
    """The titles of one search, in its order, and how many there are without the limit."""
    c = [("kind = ?", (l["kind"],)), ("votes >= ?", (l.get("votes") or USUAL_VOTES,))]
    for word in (l.get("title") or "").split():
        c.append(("title LIKE ? ESCAPE '\\'", ("%%%s%%" % re.sub(r"([\\%_])", r"\\\1", word),)))
    if p := l.get("person"):
        c.append(("id IN (SELECT work FROM roles WHERE person = ?%s)" % (" AND role = ?" if p["role"] else ""), (int(p["id"][2:]), *([p["role"]] if p["role"] else []))))
    for key, condition in (("form", "form = ?"), ("rating", "rating >= ?"), ("from", "year >= ?"), ("to", "year BETWEEN 1 AND ?"), ("shortest", "minutes >= ?"), ("longest", "minutes BETWEEN 1 AND ?")):
        if l.get(key):
            c.append((condition, (l[key],)))
    if l.get("genre"):
        c.append(("INSTR(',' || genres || ',', ?)", (",%s," % l["genre"],)))
    for key, column in (("language", "languages"), ("country", "countries")):
        if l.get(key):
            c.append(("%s != '' AND INSTR(%s, ?)" % (column, column), ("|%s|" % l[key],)))
    r = rows(folder, stamp(folder), l["count"], l["sort"], *c)
    return [as_title(x[0], x[1:-1]) for x in r], r[0][-1] if r else 0


def choices(folder):
    """Languages and countries to choose from, those with only a few titles left out."""
    r = {}
    for column in ("languages", "countries"):
        count = {}
        for l, n in ask(folder, "SELECT %s, COUNT(*) FROM origins GROUP BY 1" % column) or []:
            for x in filter(None, l.split("|")):
                count[x] = count.get(x, 0) + n
        r[column] = sorted(k for k, n in count.items() if n >= 5)
    return r


def one_title(folder, i):
    l = ask(folder, "SELECT %s FROM titles WHERE id = ?" % ", ".join(COLUMNS), int(i[2:])) if re.fullmatch(r"tt\d{7,10}", i) else None
    return as_title(int(i[2:]), l[0]) if l else None


def details(folder):
    return refresh.load(os.path.join(folder, DETAILS))


def complete(folder, items):
    """Fetches what the page and Sonarr need for the titles of saved lists that are not on the other lists. Each title is asked for once."""
    path, known = os.path.join(folder, DETAILS), details(folder)
    missing = [f for f in items if f["id"] not in known]
    if not missing:
        return
    with ThreadPoolExecutor(8) as p:
        for i, d in p.map(lambda f: refresh.fetch_details(f["kind"], f["id"], ""), missing):
            if d:
                known[i] = {k: v for k, v in d.items() if k in SHOWN and v}
    refresh.save(path, known)
    for f in missing:
        if f["kind"] == "series" and f["id"] in known and not known[f["id"]].get("tvdb") and (t := refresh.tvdb(f["id"])):
            known[f["id"]]["tvdb"] = t
    refresh.save(path, known)
    found = {}
    try:
        refresh.links([f["id"] for f in missing], set(), found)
    except Exception as e:  # without these the icons open a search
        print("Wikidata:", e, flush=True)
    for i, d in found.items():
        if i in known:
            known[i].update({k: v for k, v in d.items() if v})
    refresh.save(path, known)


if __name__ == "__main__":
    try:
        renew(sys.argv[1])
    finally:
        fill_origins(sys.argv[1])
