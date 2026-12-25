"""CatalogARR: stranica, odabir svakog korisnika i izvoz lista u obliku koji čitaju Radarr i Sonarr. Veza s njima je u programi.py."""
import functools, itertools, json, os, re, sys, threading, unicodedata
from http.cookies import CookieError, SimpleCookie
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import korisnici, programi, zahtjevi

WEB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web")
BRAVA = threading.Lock()
TOP, NAJMANJE, NAJVISE = 250, 10, 1000
ISPRED = {"film": "", "serija": "serije-"}
KRITICARI = {"sight-and-sound", "metacritic", "rotten-tomatoes", "afi"}
# imena u adresi za izvoz; stare adrese /lista/... i dalje rade
ENGLESKI = {"popular": "popularni", "upcoming": "uskoro", "my-list": "moja", "series-top": "serije-top", "series-popular": "serije-popularni", "series-upcoming": "serije-uskoro", "series-my-list": "serije-moja"}
UGRADENE = {i + k for i in ISPRED.values() for k in ("top", "popularni", "uskoro", "moja")} | KRITICARI

OSOBNE = {"moja", "serije-moja"}
KOLACIC = "catalogarr"
ADMINOVO = {"/postavke", "/programs", "/users"}
NAREDBE = ADMINOVO | {"/setup", "/login", "/logout", "/password", "/moja", "/add", "/requests"}


def ucitaj(mapa, ime, inace):
    try:
        with open(os.path.join(mapa, ime), encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return inace


def spremi(mapa, ime, d):
    put = os.path.join(mapa, ime)
    with open(put + ".novo", "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False)
    os.replace(put + ".novo", put)


def postavke(mapa):
    p = {"top": TOP, "serije_top": TOP, "liste": [], "redoslijed": [], **ucitaj(mapa, "postavke.json", {})}
    return {**p, "liste": [{"vrsta": "film", **l} for l in p["liste"]]}


def cijeli(v, od, do):
    if type(v) is not int or not od <= v <= do:
        raise ValueError
    return v


def provjeri(d, stare):
    """Vraća čiste postavke. Oznaka liste je dio adrese koju čita Radarr ili Sonarr, pa se ona i vrsta nakon stvaranja ne mijenjaju."""
    vrste = {l["id"]: l["vrsta"] for l in stare["liste"]}
    if not isinstance(d["liste"], list) or len(d["liste"]) > 20:
        raise ValueError
    nove = []
    for l in d["liste"]:
        naziv, zanr = l["naziv"].strip(), l.get("zanr") or ""
        od, do = (cijeli(l[k], 1900, 2100) if l.get(k) else None for k in ("od", "do"))
        if not 0 < len(naziv) <= 40 or not re.fullmatch(r"[A-Za-z-]{0,20}", zanr) or (od and do and od > do):
            raise ValueError
        vrsta = vrste.get(l.get("id"), l.get("vrsta", "film"))
        if vrsta not in ISPRED:
            raise ValueError
        nove.append({"id": l.get("id") or "", "vrsta": vrsta, "naziv": naziv, "broj": cijeli(l["broj"], 1, NAJVISE), "zanr": zanr, "od": od, "do": do})
    zauzeto = {"postavke", *UGRADENE, *ENGLESKI}
    for l in sorted(nove, key=lambda l: not l["id"]):  # prvo postojeće, da im nova ne uzme oznaku
        if l["id"]:
            if not re.fullmatch(r"[a-z0-9-]{1,50}", l["id"]) or l["id"] in zauzeto:
                raise ValueError
        else:
            ascii_ = unicodedata.normalize("NFKD", l["naziv"].lower().replace("đ", "d")).encode("ascii", "ignore").decode()
            osnova = re.sub(r"[^a-z0-9]+", "-", ascii_).strip("-") or "lista"
            l["id"] = next(o for n in itertools.count(1) if (o := osnova if n == 1 else "%s-%d" % (osnova, n)) not in zauzeto)
        zauzeto.add(l["id"])
    red = d.get("redoslijed", [])
    if not isinstance(red, list) or len(red) > 100 or not all(isinstance(i, str) for i in red):
        raise ValueError
    zna = UGRADENE | {l["id"] for l in nove}
    return {**{k: cijeli(d[k], NAJMANJE, NAJVISE) for k in ("top", "serije_top")}, "liste": nove, "redoslijed": [i for i in dict.fromkeys(red) if i in zna]}


def izdvoji(rang, l):
    return [f for f in rang if (not l["zanr"] or l["zanr"] in f["zanrovi"])
            and (not l["od"] or f["godina"] >= l["od"]) and (not l["do"] or f["godina"] <= l["do"])][:l["broj"]]


def liste(mapa):
    """Sve liste po nazivu iz adrese. Filmovi i serije se nikad ne miješaju: filmove čita Radarr, serije Sonarr."""
    d, p, izlaz = ucitaj(mapa, "filmovi.json", {}), postavke(mapa), {}
    for vrsta, ispred in ISPRED.items():
        v = d.get(vrsta, {})
        rang = v.get("rang", [])
        izlaz[ispred + "top"] = rang[:p[ispred.replace("-", "_") + "top"]]
        izlaz.update({l["id"]: izdvoji(rang, l) for l in p["liste"] if l["vrsta"] == vrsta})
        izlaz.update({ispred + k: v.get(k, []) for k in ("popularni", "uskoro")})
    izlaz.update({k: l for k, l in d.get("kriticari", {}).items() if k in KRITICARI})
    return izlaz


def vrsta_liste(mapa, ime):
    return next((l["vrsta"] for l in postavke(mapa)["liste"] if l["id"] == ime), "serija" if ime in UGRADENE and ime.startswith("serije-") else "film")


def moja(mapa, k):
    return ucitaj(mapa, korisnici.lista(k), [])


def lista(mapa, ime, k=None):
    """Osobne liste traže korisnika, ostale su svima iste."""
    if ime in OSOBNE:
        return [f for f in moja(mapa, k) if f.get("vrsta", "film") == vrsta_liste(mapa, ime)] if k else None
    return liste(mapa).get(ime)


def izvoz(vrsta, l):
    if vrsta == "serija":  # Sonarr traži TVDB oznaku
        return [{"title": f["naslov"], "tvdbId": int(f["tvdb"]), "imdbId": f["id"]} for f in l if f.get("tvdb")]
    return [{"title": f["naslov"], "imdb_id": f["id"]} for f in l if f.get("vrsta", "film") == "film"]


def poznati(mapa):
    return {f["id"]: {"vrsta": vrsta_liste(mapa, ime), **f} for ime, l in liste(mapa).items() for f in l}


def promijeni(mapa, k, dodaj, makni):
    """Prima samo oznake naslova koje stranica već ima; vraća novi odabir."""
    with BRAVA:
        svi = poznati(mapa) if dodaj else {}
        odabir = {f["id"]: f for f in moja(mapa, k)}
        for i in dodaj:
            if i in svi:
                odabir.setdefault(i, svi[i])
        for i in makni:
            odabir.pop(i, None)
        spremi(mapa, korisnici.lista(k), list(odabir.values()))
        return list(odabir.values())


class Stranica(SimpleHTTPRequestHandler):
    def __init__(self, *a, mapa, **k):
        self.mapa = mapa
        super().__init__(*a, directory=WEB, **k)

    def json(self, d, kod=200, kolacic=None):
        b = json.dumps(d, ensure_ascii=False).encode()
        self.send_response(kod)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(b)))
        if kolacic:
            self.send_header("Set-Cookie", kolacic)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(b)

    def end_headers(self):
        self.send_header("Cache-Control", "no-cache")
        self.send_header("X-Content-Type-Options", "nosniff")
        super().end_headers()

    def token(self):
        try:
            c = SimpleCookie(self.headers.get("Cookie") or "").get(KOLACIC)
        except CookieError:
            return None
        return c.value if c else None

    def kolacic(self, t, traje=korisnici.TRAJE):
        # Secure samo kad stranica stvarno ide preko https, inače preglednik ne bi spremio prijavu
        return "%s=%s; Path=/; Max-Age=%d; HttpOnly; SameSite=Lax%s" % (KOLACIC, t, traje, "; Secure" if self.headers.get("X-Forwarded-Proto") == "https" else "")

    def smije(self, put):
        """Prijavljeni korisnik, ili None nakon što je odbijenica već poslana."""
        k = korisnici.iz_prijave(self.mapa, self.token())
        if not k:
            self.json({"error": "Please sign in."}, 401)
        elif (put in ADMINOVO and not k["admin"]) or (put == "/add" and not k["dodaje"]):
            self.json({"error": "Your account is not allowed to do this."}, 403)
        else:
            return k

    def do_GET(self):
        put, mapa = self.path.split("?")[0], self.mapa
        if put == "/session":
            k = korisnici.iz_prijave(mapa, self.token())
            return self.json({"setup": not korisnici.svi(mapa), "user": {**korisnici.javno(k), "listKey": k["kljuc"]} if k else None})
        # izvoz je bez prijave jer ga čitaju Radarr i Sonarr; osobne liste zato u adresi imaju tajni ključ korisnika
        if m := re.fullmatch(r"/(lista|list)/(?:([0-9a-f]{32})/)?([^/]+)\.json", put):
            ime = ENGLESKI.get(m[3], m[3]) if m[1] == "list" else m[3]
            l = lista(mapa, ime, korisnici.iz_kljuca(mapa, m[2]) if m[2] else None)
            return self.json({}, 404) if l is None else self.json(izvoz(vrsta_liste(mapa, ime), l))
        if put not in ("/filmovi.json", "/library", "/programs", "/users", "/requests"):
            return super().do_GET()
        if not (k := self.smije(put)):
            return
        if put == "/filmovi.json":
            d = ucitaj(mapa, "filmovi.json", None)
            return self.json({"osvjezeno": d["osvjezeno"], "greske": d["greske"], "liste": liste(mapa), "moja": moja(mapa, k), "postavke": postavke(mapa)}) if d else self.json({}, 503)
        if put == "/requests":
            return self.json(zahtjevi.popis(mapa, k))
        self.json({"/library": programi.knjiznica, "/programs": programi.stanje, "/users": lambda m: [korisnici.javno(x) for x in korisnici.svi(m)]}[put](mapa))

    def do_POST(self):
        # traženi Content-Type sprječava da druga web stranica šalje naredbe iz tvog preglednika
        duljina, put = int(self.headers.get("Content-Length") or 0), self.path
        if put not in NAREDBE or self.headers.get("Content-Type") != "application/json" or not 0 < duljina < 100_000:
            self.rfile.read(min(max(duljina, 0), 100_000))  # nepročitan sadržaj prekinuo bi vezu prije odgovora
            self.close_connection = True
            return self.json({}, 400)
        try:
            d = json.loads(self.rfile.read(duljina))
            if put in ("/setup", "/login"):
                k = korisnici.novi(self.mapa, d["name"], d["password"], True, admin=True) if put == "/setup" else korisnici.prijavi(self.mapa, d["name"], d["password"])
                return self.json({}, kolacic=self.kolacic(korisnici.otvori(self.mapa, k)))
            if k := self.smije(put):
                getattr(self, "naredba_" + put[1:])(d, k)
        except (programi.Greska, korisnici.Greska) as e:
            self.json({"error": str(e)}, 422)
        except (ValueError, AttributeError, KeyError, TypeError):
            self.json({}, 400)

    def naredba_logout(self, d, k):
        korisnici.zatvori(self.mapa, token=self.token())
        self.json({}, kolacic=self.kolacic("", 0))

    def naredba_password(self, d, k):
        korisnici.prijavi(self.mapa, k["ime"], d["old"])
        korisnici.nova_lozinka(self.mapa, k["id"], d["new"], osim=self.token())
        self.json({})

    def naredba_users(self, d, k):
        r = korisnici.upravljaj(self.mapa, d)
        if d["action"] == "remove":
            zahtjevi.makni(self.mapa, korisnik=d["id"])
        self.json(r)

    def naredba_postavke(self, d, k):
        with BRAVA:
            d = provjeri(d, postavke(self.mapa))
            spremi(self.mapa, "postavke.json", d)
        self.json(postavke(self.mapa))

    def naredba_programs(self, d, k):
        self.json(programi.povezi(self.mapa, d))

    def naredba_add(self, d, k):
        self.json(zahtjevi.dodaj(self.mapa, self.naslov(d["id"], k), k))

    def naslov(self, i, k):
        return ({f["id"]: {"vrsta": "film", **f} for f in moja(self.mapa, k)} | poznati(self.mapa))[i]

    def naredba_requests(self, d, k):
        if d["action"] in ("approve", "decline"):
            if not k["admin"]:
                return self.json({"error": "Your account is not allowed to do this."}, 403)
            zahtjevi.odluci(self.mapa, d["id"], d["action"] == "approve")
        elif d["action"] == "send":
            zahtjevi.posalji(self.mapa, k, self.naslov(d["id"], k))
        elif d["action"] == "cancel" and isinstance(d["id"], str):
            zahtjevi.makni(self.mapa, naslov=d["id"], korisnik=k["id"])
        else:
            raise ValueError
        self.json(zahtjevi.popis(self.mapa, k))

    def naredba_moja(self, d, k):
        dodaj, makni = d.get("dodaj", []), d.get("makni", [])
        if not all(isinstance(l, list) and all(isinstance(i, str) for i in l) for l in (dodaj, makni)):
            raise ValueError
        self.json(promijeni(self.mapa, k, dodaj, makni))

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    ThreadingHTTPServer(("", int(sys.argv[2])), functools.partial(Stranica, mapa=sys.argv[1])).serve_forever()
