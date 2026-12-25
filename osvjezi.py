"""CatalogARR: skuplja filmove i serije i sprema filmovi.json za stranicu. Bez veze s Radarrom i Sonarrom."""
import concurrent.futures as cf, csv, datetime as dt, gzip, io, json, os, sys, time, urllib.error, urllib.parse, urllib.request

MAPA = sys.argv[1] if len(sys.argv) > 1 else "."
CILJ, PREDMEMORIJA, VEZE = (os.path.join(MAPA, i) for i in ("filmovi.json", "detalji.json", "veze.json"))
IMDB = "https://datasets.imdbws.com/title.%s.tsv.gz"
MDBLIST = "https://mdblist.com/lists/%s/json"
DETALJI = "https://v3-cinemeta.strem.io/meta/%s/%s.json"
TVMAZE = "https://api.tvmaze.com/lookup/shows?imdb=%s"
KRITICARI = os.path.join(os.path.dirname(os.path.abspath(__file__)), "kriticari.json")  # {lista: [[mjesto, IMDb oznaka, naslov, godina, "serija" ako nije film]]}
WIKIDATA = "https://query.wikidata.org/sparql"
POPULARNI = {"film": ["linaspurinis/imdb-moviemeter-top-100"], "serija": ["linaspurinis/most-popular-shows-top-50", "snoak/trakt-s-trending-shows"]}
NAJAVE = {"film": ["snoak/upcoming-movies"], "serija": ["snoak/todays-most-popular-shows-on-television-stats", "linaspurinis/best-new-shows", "snoak/latest-tv-shows"]}
VRSTE = {"movie": "film", "tvSeries": "serija", "tvMiniSeries": "serija"}
# poznate greške u izvorima: krivi plakat ili kriva TVDB oznaka
ISPRAVCI = {"tt0185906": {"plakat": "https://static.tvmaze.com/uploads/images/original_untouched/80/201679.jpg"},
            "tt0795176": {"plakat": "https://static.tvmaze.com/uploads/images/original_untouched/6/15320.jpg"},
            "tt0088509": {"tvdb": 76666}}
S_OPISOM = 1000  # toliko prvih filmova dobiva opis; serije sve, jer Sonarr traži njihovu TVDB oznaku
MIN_GLASOVA, PROSJEK = 25000, 7.0  # formula koju je IMDb objavljivao za Top 250


def otvori(url):
    return urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=60)


def redci(ime):
    with otvori(IMDB % ime) as r, gzip.open(r) as z:
        yield from csv.DictReader(io.TextIOWrapper(z, "utf-8"), delimiter="\t", quoting=csv.QUOTE_NONE)


def tezina(f):
    return (f["glasovi"] * f["ocjena"] + MIN_GLASOVA * PROSJEK) / (f["glasovi"] + MIN_GLASOVA)


def rang():
    """Svi filmovi i serije s dovoljno glasova, najbolji prvi, i ocjene svih naslova za ostale liste."""
    ocjene = {r["tconst"]: (float(r["averageRating"]), int(r["numVotes"])) for r in redci("ratings") if int(r["numVotes"]) >= 100}
    d = {"film": [], "serija": []}
    for r in redci("basics"):
        o, g = ocjene.get(r["tconst"], (0, 0))
        vrsta = VRSTE.get(r["titleType"])
        if g < MIN_GLASOVA or not vrsta or (vrsta == "film" and "Documentary" in r["genres"]):
            continue
        d[vrsta].append({"id": r["tconst"], "naslov": r["primaryTitle"], "godina": int(r["startYear"]) if r["startYear"].isdigit() else 0,
                         "ocjena": o, "glasovi": g, "zanrovi": r["genres"].split(",")})
    for v in d.values():
        v.sort(key=lambda f: -tezina(f))
        if len(v) < 250:
            raise ValueError("premalo naslova")
    return d, ocjene


def mdblist(imena, vrsta):
    """Spaja liste redom, bez ponavljanja."""
    f = {}
    for ime in imena:
        with otvori(MDBLIST % ime) as r:
            d = json.load(r)
        for x in sorted(d, key=lambda x: x["rank"]):
            if x.get("imdb_id") and x["mediatype"] == {"film": "movie", "serija": "show"}[vrsta]:
                f.setdefault(x["imdb_id"], {"id": x["imdb_id"], "naslov": x["title"], "godina": x["release_year"] or 0,
                                            **({"tvdb": x["tvdbid"]} if x.get("tvdbid") else {})})
    if not f:
        raise ValueError("lista je prazna")
    return list(f.values())


def dan(t):
    return dt.datetime.fromisoformat(t).astimezone().date().isoformat()


def premijera(epizode, danas):
    """Prva buduća prva epizoda neke sezone: (datum, sezona)."""
    d = [(dan(e["released"]), e["season"]) for e in epizode if e.get("released") and e.get("season") and (e.get("episode") or e.get("number")) == 1]
    return min((x for x in d if x[0] > danas), default=None)


def detalj(vrsta, i, danas, pokusaj=1):
    try:
        with otvori(DETALJI % ({"film": "movie", "serija": "series"}[vrsta], i)) as r:
            m = json.load(r).get("meta") or {}
        d = {"opis": m.get("description") or "", "izlazak": (m.get("released") or "")[:10], "trajanje": m.get("runtime") or "", "zanrovi": m.get("genres") or []}
        if vrsta == "serija":
            d.update(tvdb=m.get("tvdb_id"), traje=m.get("status") != "Ended", iduca=premijera(m.get("videos") or [], danas))
        return i, d
    except Exception:
        if pokusaj < 3:
            time.sleep(2)
            return detalj(vrsta, i, danas, pokusaj + 1)
        return i, None


def tvdb(i):
    """Druga prilika za TVDB oznaku; TVmaze dopušta 20 upita u 10 sekundi."""
    time.sleep(0.6)
    try:
        with otvori(TVMAZE % i) as r:
            return json.load(r)["externals"]["thetvdb"]
    except Exception:
        return None


def wikidata(upit):
    """Kad kaže da je upita previše, čeka koliko traži i pokušava ponovno."""
    r = urllib.request.Request(WIKIDATA, urllib.parse.urlencode({"query": upit}).encode(), {"User-Agent": "imdb-lista/1.0", "Accept": "application/sparql-results+json"})
    for pokusaj in range(3):
        try:
            with urllib.request.urlopen(r, timeout=90) as o:
                return json.load(o)["results"]["bindings"]
        except urllib.error.HTTPError as e:
            cekaj = e.headers.get("Retry-After") or ""
            if e.code != 429 or pokusaj == 2 or int(cekaj if cekaj.isdigit() else 65) > 180:
                raise
            time.sleep(int(cekaj) + 1 if cekaj.isdigit() else 65)


def veze(popis, svjezi, znane, rok=480):
    """Adrese naslova na Rotten Tomatoesu (rt) i Metacriticu (mc) prema IMDb oznaci. Novi se naslovi pitaju ponovno, ostali samo jednom."""
    treba, kraj = [i for i in dict.fromkeys(popis) if i not in znane or (i in svjezi and len(znane[i]) < 2)], time.monotonic() + rok
    for n in range(0, len(treba), 400):
        if time.monotonic() > kraj:
            raise TimeoutError("ostatak ide idući put")
        dio = treba[n:n + 400]
        for b in wikidata("SELECT ?i ?rt ?mc WHERE { VALUES ?i { %s } ?x wdt:P345 ?i . OPTIONAL { ?x wdt:P1258 ?rt } OPTIONAL { ?x wdt:P1712 ?mc } }" % " ".join('"%s"' % i for i in dio)):
            z = znane.setdefault(b["i"]["value"], {})
            for k in ("rt", "mc"):
                if k in b:  # kad ih je više, najkraća je osnovna stranica naslova
                    z[k] = min(filter(None, (z.get(k), b[k]["value"])), key=lambda v: (len(v), v))
        for i in dio:
            znane.setdefault(i, {})
        time.sleep(5)


def ucitaj(put):
    try:
        with open(put, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def spremi(put, d):
    with open(put + ".novo", "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False)
    os.replace(put + ".novo", put)


def uskoro(vrsta, popis, danas):
    """Filmovi: još nisu izašli. Serije: nova serija ili nova sezona s poznatim datumom, ili serija najavljena za iduće godine."""
    d = []
    for f in {f["id"]: f for f in popis}.values():
        if vrsta == "serija" and f.get("iduca"):
            d.append({**f, "izlazak": f["iduca"][0], "sezona": f["iduca"][1]})
        elif vrsta == "film" and f.get("izlazak"):
            if f["izlazak"] > danas:
                d.append(f)
        elif not f.get("ocjena") and f["godina"] > int(danas[:4]):  # bez datuma samo od iduće godine
            d.append({k: v for k, v in f.items() if k != "izlazak"})
    return sorted(d, key=lambda f: (not f.get("izlazak"), f.get("izlazak") or str(f["godina"])))


def main():
    prije, greske, danas = ucitaj(CILJ), [], dt.date.today().isoformat()

    def probaj(ime, f, staro):
        try:
            return f()
        except Exception as e:
            greske.append("%s: %s" % (ime, e))
            return staro

    top, ocjene = probaj("IMDb", rang, ({v: prije.get(v, {}).get("rang", []) for v in ("film", "serija")}, {}))
    spremljeno, izlaz = ucitaj(PREDMEMORIJA), {}
    for vrsta in ("film", "serija"):
        staro = prije.get(vrsta, {})
        pop = probaj("Popularni, " + vrsta, lambda: mdblist(POPULARNI[vrsta], vrsta)[:100], staro.get("popularni", []))
        najave = probaj("Uskoro, " + vrsta, lambda: mdblist(NAJAVE[vrsta], vrsta), staro.get("uskoro", []))
        # novi naslovi i serije koje još traju pitaju se svaki put, ostali samo jednom
        svjezi = {f["id"] for f in pop + najave}
        jednom = {f["id"] for f in (top[vrsta] if vrsta == "serija" else top[vrsta][:S_OPISOM])}
        treba = svjezi | {i for i in jednom if i not in spremljeno or (vrsta == "serija" and spremljeno[i].get("traje", True))}
        with cf.ThreadPoolExecutor(8) as p:
            for i, d in p.map(lambda i: detalj(vrsta, i, danas), treba):
                if d:
                    if vrsta == "serija" and not d["tvdb"]:
                        d["tvdb"] = spremljeno.get(i, {}).get("tvdb")
                    spremljeno[i] = d
        if vrsta == "serija":
            bez = dict.fromkeys(f["id"] for f in top[vrsta] + pop if not f.get("tvdb") and not spremljeno.get(f["id"], {}).get("tvdb"))
            for i in list(bez)[:150]:
                spremljeno.setdefault(i, {})["tvdb"] = tvdb(i)
        for f in top[vrsta] + pop + najave:
            for k, v in spremljeno.get(f["id"], {}).items():
                if v and not (k in ("zanrovi", "tvdb") and f.get(k)):
                    f[k] = v
            f.update(ISPRAVCI.get(f["id"], {}))
            if f["id"] in ocjene:
                f["ocjena"], f["glasovi"] = ocjene[f["id"]]
        buduci = uskoro(vrsta, pop + najave + (top[vrsta] if vrsta == "serija" else []), danas)
        ne = {f["id"] for f in buduci if f.get("sezona", 1) == 1}  # nova sezona ne miče seriju s popularnih
        izlaz[vrsta] = {"rang": top[vrsta], "popularni": [f for f in pop if f["id"] not in ne], "uskoro": buduci}
        print(vrsta, {k: len(v) for k, v in izlaz[vrsta].items()})
    kriticari = {k: [{"mjesto": m, "id": i, "naslov": n, "godina": g, **({"vrsta": v[0]} if v else {})} for m, i, n, g, *v in l] for k, l in ucitaj(KRITICARI).items()}
    with cf.ThreadPoolExecutor(8) as p:
        spremljeno.update((i, d) for i, d in p.map(lambda x: detalj(x[1], x[0], danas), {(f["id"], f.get("vrsta", "film")) for l in kriticari.values() for f in l if f["id"] not in spremljeno}) if d)
    for f in (f for l in kriticari.values() for f in l):
        f.update({k: v for k, v in spremljeno.get(f["id"], {}).items() if v and k in ("opis", "izlazak", "trajanje", "zanrovi", "tvdb")})
        if f["id"] in ocjene:
            f["ocjena"], f["glasovi"] = ocjene[f["id"]]
    izlaz["kriticari"] = kriticari
    print("kriticari", {k: len(l) for k, l in kriticari.items()})
    # prvo ono što se vidi na stranici, zatim ostatak poretka iz kojeg nastaju vlastite liste
    novi = [f for v in ("film", "serija") for k in ("popularni", "uskoro") for f in izlaz[v][k]]
    svi = novi + [f for l in kriticari.values() for f in l] + [f for v in ("film", "serija") for f in izlaz[v]["rang"][:250]] + [f for v in ("film", "serija") for f in izlaz[v]["rang"][250:]]
    znane = ucitaj(VEZE)
    try:
        veze([f["id"] for f in svi], {f["id"] for f in novi}, znane)
    except Exception as e:  # bez adrese ikona otvara pretragu, pa to nije greška liste
        print("Wikidata:", e)
    for f in svi:
        f.update(znane.get(f["id"], {}))
    print("veze", len({f["id"] for f in svi}), {k: len({f["id"] for f in svi if f.get(k)}) for k in ("rt", "mc")})
    spremi(VEZE, znane)
    spremi(PREDMEMORIJA, spremljeno)
    spremi(CILJ, {"osvjezeno": dt.datetime.now().astimezone().isoformat(timespec="minutes"), "greske": greske, **izlaz})
    print("greske", greske)


if __name__ == "__main__":
    main()
