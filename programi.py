"""Veza s Radarrom i Sonarrom: što je već u zbirci i dodavanje naslova. Adresu i ključ upisuje korisnik u postavkama; ključ nikad ne ide u preglednik."""
import http.client, json, os, re, threading, time, unicodedata, urllib.error, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor

NAZIV = {"radarr": "Radarr", "sonarr": "Sonarr"}
ZBIRKA = {"radarr": "movie", "sonarr": "series"}
SVJEZE = 60  # sekundi vrijedi zapamćena zbirka
BRAVA = threading.Lock()
zapamceno = {}


class Greska(Exception):
    """Poruka koju vidi korisnik."""


class BezPreusmjeravanja(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a):  # preusmjeren zahtjev odnio bi ključ na drugu adresu
        return None


OTVARAC = urllib.request.build_opener(urllib.request.ProxyHandler({}), BezPreusmjeravanja)


def ucitaj(mapa):
    try:
        with open(os.path.join(mapa, "programi.json"), encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return {}


def zapisi(mapa, ime, p):
    with BRAVA:
        d = {k: v for k, v in ucitaj(mapa).items() if k != ime}
        if p:
            d[ime] = p
        put = os.path.join(mapa, "programi.json")
        with open(os.open(put + ".novo", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False)
        os.replace(put + ".novo", put)
        zapamceno.pop((mapa, ime), None)


def razlog(e):
    try:
        d = json.load(e)
        d = d[0] if isinstance(d, list) else d
        return str(d.get("errorMessage") or d.get("message") or "")[:200]
    except (ValueError, AttributeError, IndexError, OSError):
        return ""


def pitaj(ime, p, put, tijelo=None, **upit):
    n = NAZIV[ime]
    r = urllib.request.Request(p["url"] + "/api/v3/" + put + ("?" + urllib.parse.urlencode(upit) if upit else ""), None if tijelo is None else json.dumps(tijelo).encode(),
                               {"X-Api-Key": p["key"], "Accept": "application/json", "Content-Type": "application/json"})
    try:
        with OTVARAC.open(r, timeout=20) as o:
            return json.load(o)
    except urllib.error.HTTPError as e:
        with e:
            if e.code in (401, 403):
                raise Greska("%s did not accept the API key." % n)
            if 300 <= e.code < 400:
                raise Greska("This address redirects somewhere else. Enter the final address of %s." % n)
            if e.code == 404:
                raise Greska("%s was not found at this address." % n if put == "system/status" else "%s could not find this title." % n)
            raise Greska("%s reported an error: %s" % (n, razlog(e) or "code %d" % e.code))
    except ValueError:
        raise Greska("%s was not found at this address." % n)
    except (OSError, http.client.HTTPException):
        raise Greska("%s did not respond at this address." % n)


def opcije(ime, p):
    s = pitaj(ime, p, "system/status")
    if not isinstance(s, dict) or s.get("appName") != NAZIV[ime]:
        raise Greska("There is no %s at this address." % NAZIV[ime])
    with ThreadPoolExecutor(2) as x:
        profili, mape = x.map(lambda k: pitaj(ime, p, k), ("qualityprofile", "rootfolder"))
    if not profili or not mape:
        raise Greska("%s has no quality profile or root folder yet. Add them there first." % NAZIV[ime])
    return {"version": s.get("version", ""), "profiles": [{"id": i["id"], "name": i["name"]} for i in profili], "folders": [m["path"] for m in mape]}


def javno(p, o=None):
    """Ono što smije vidjeti preglednik: sve osim ključa."""
    return {**{k: p[k] for k in ("url", "profile", "folder", "search")}, **(o or {})} if p else {}


def stanje(mapa):
    def jedan(ime):
        p = ucitaj(mapa).get(ime)
        if not p:
            return ime, {}
        try:
            return ime, javno(p, opcije(ime, p))
        except Greska as e:
            return ime, {**javno(p), "error": str(e)}
    with ThreadPoolExecutor(2) as x:
        return dict(x.map(jedan, NAZIV))


def adresa(t):
    t = t.strip().rstrip("/")
    t = t if "://" in t else "http://" + t
    try:
        u = urllib.parse.urlsplit(t)
        u.port  # neispravan port baca ValueError
    except ValueError:
        raise Greska("This address is not valid.")
    if u.scheme not in ("http", "https") or not u.hostname or u.username is not None or u.query or u.fragment or re.search(r"[^\x21-\x7e]", t):
        raise Greska("This address is not valid. Example: http://192.0.2.10:7878")
    return t


def povezi(mapa, d):
    """Provjerava adresu i ključ pa ih sprema. Prazna adresa prekida vezu."""
    ime = d["program"]
    if ime not in NAZIV or not all(isinstance(d.get(k, ""), str) for k in ("url", "key", "folder")):
        raise ValueError
    if not d["url"].strip():
        zapisi(mapa, ime, None)
        return {}
    url, stari, key = adresa(d["url"]), ucitaj(mapa).get(ime, {}), d.get("key", "").strip()
    if not key:  # spremljeni ključ vrijedi samo za adresu uz koju je upisan
        if stari.get("url") != url:
            raise Greska("Enter the API key for this address.")
        key = stari["key"]
    if not re.fullmatch(r"[\x21-\x7e]{1,200}", key):
        raise Greska("The API key is not valid.")
    p = {"url": url, "key": key}
    o = opcije(ime, p)
    p["profile"] = d.get("profile") if d.get("profile") in [i["id"] for i in o["profiles"]] else o["profiles"][0]["id"]
    p["folder"] = d.get("folder") if d.get("folder") in o["folders"] else o["folders"][0]
    p["search"] = d.get("search", True) is True
    zapisi(mapa, ime, p)
    return javno(p, o)


def kako(ime, x):
    if ime == "radarr":
        return "have" if x.get("hasFile") else "added"
    s = x.get("statistics") or {}
    return "added" if not s.get("episodeFileCount") else "have" if s.get("percentOfEpisodes", 0) >= 100 else "partial"


def oznake(ime, x):
    return [str(k) for k in ((x.get("imdbId"),) if ime == "radarr" else (x.get("imdbId"), x.get("tvdbId"))) if k]


def zbirka(mapa, ime, p):
    with BRAVA:
        t, d = zapamceno.get((mapa, ime), (0, None))
    if d is None or time.monotonic() - t > SVJEZE:
        d = {k: kako(ime, x) for x in pitaj(ime, p, ZBIRKA[ime]) for k in oznake(ime, x)}
        with BRAVA:
            zapamceno[mapa, ime] = (time.monotonic(), d)
    return d


def knjiznica(mapa):
    """Za svaki povezani program {oznaka: stanje} ili greška."""
    d = ucitaj(mapa)

    def jedan(ime):
        try:
            return ime, {"titles": zbirka(mapa, ime, d[ime])}
        except Greska as e:
            return ime, {"titles": {}, "error": str(e)}
    with ThreadPoolExecutor(2) as x:
        return dict(x.map(jedan, [i for i in NAZIV if i in d]))


def program(vrsta):
    return "sonarr" if vrsta == "serija" else "radarr"


def ime_oznake(korisnik):
    """Radarr i Sonarr u oznaci primaju samo mala slova bez kvačica, brojke i crticu."""
    t = unicodedata.normalize("NFKD", korisnik.lower().replace("đ", "d")).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", t).strip("-") or "user"


def oznake_korisnika(ime, p, korisnici):
    ima = {t["label"].lower(): t["id"] for t in pitaj(ime, p, "tag")}
    return [ima[o] if o in ima else pitaj(ime, p, "tag", {"label": o})["id"] for o in dict.fromkeys(map(ime_oznake, korisnici))]


def dodaj(mapa, f, vrsta, korisnici):
    ime = program(vrsta)
    p = ucitaj(mapa).get(ime)
    if not p:
        raise Greska("%s is not connected. Open Settings." % NAZIV[ime])
    if ime == "radarr":
        x = pitaj(ime, p, "movie/lookup/imdb", imdbId=f["id"])
        nasao = isinstance(x, dict) and x.get("imdbId") == f["id"] and x.get("tmdbId")
    else:
        l = pitaj(ime, p, "series/lookup", term="tvdb:%s" % f["tvdb"] if f.get("tvdb") else "imdb:" + f["id"])
        x = next((s for s in l if s.get("tvdbId") and (str(s["tvdbId"]) == str(f["tvdb"]) if f.get("tvdb") else s.get("imdbId") == f["id"])), None)
        nasao = x
    if not nasao:
        raise Greska("%s could not find this title." % NAZIV[ime])
    if not x.get("id"):
        novo = {k: v for k, v in x.items() if k not in ("id", "path")}
        novo.update(qualityProfileId=p["profile"], rootFolderPath=p["folder"], monitored=True, tags=oznake_korisnika(ime, p, korisnici))
        if ime == "radarr":
            novo.update(minimumAvailability="released", addOptions={"searchForMovie": p["search"]})
        else:
            novo.update(seasonFolder=True, addOptions={"monitor": "all", "searchForMissingEpisodes": p["search"]})
        x = pitaj(ime, p, ZBIRKA[ime], novo)
    s = kako(ime, x)
    with BRAVA:
        if (mapa, ime) in zapamceno:
            zapamceno[mapa, ime][1].update(dict.fromkeys([f["id"], *oznake(ime, x)], s))
    return {"state": s}
