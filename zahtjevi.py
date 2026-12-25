"""Zahtjevi korisnika koji ne smiju sami dodavati: administrator ih odobri ili odbije."""
import threading, time
import korisnici, programi

BRAVA = threading.RLock()
NAJVISE = 100  # otvorenih zahtjeva po korisniku


def svi(mapa):
    return korisnici.ucitaj(mapa, "zahtjevi.json", [])


def spremi(mapa, l):
    korisnici.spremi(mapa, "zahtjevi.json", l)


def imena(mapa, i):
    """Tko čeka ovaj naslov, redom kojim su tražili."""
    ime = {k["id"]: k["ime"] for k in korisnici.svi(mapa)}
    return [ime[z["korisnik"]] for z in svi(mapa) if z["naslov"]["id"] == i and z["ceka"] and z["korisnik"] in ime]


def popis(mapa, k):
    """Administrator vidi sve što čeka, ostali samo svoje zahtjeve."""
    d = {}
    for z in svi(mapa):
        if z["ceka"] if k["admin"] else z["korisnik"] == k["id"]:
            d.setdefault(z["naslov"]["id"], {"title": z["naslov"], "state": "waiting" if z["ceka"] else "declined"})
    return [{**z, "users": imena(mapa, i)} if k["admin"] else z for i, z in d.items()]


def makni(mapa, naslov=None, korisnik=None):
    with BRAVA:
        spremi(mapa, [z for z in svi(mapa) if not ((naslov is None or z["naslov"]["id"] == naslov) and (korisnik is None or z["korisnik"] == korisnik))])


def dodaj(mapa, f, k=None):
    """Dodaje naslov s oznakama svih koji su ga tražili i time zatvara njihove zahtjeve."""
    with BRAVA:
        tko = imena(mapa, f["id"])
        if k and k["ime"] not in tko:
            tko.insert(0, k["ime"])
        if not tko:
            raise ValueError
        s = programi.dodaj(mapa, f, f["vrsta"], tko)
        makni(mapa, naslov=f["id"])
    return s


def posalji(mapa, k, f):
    ime = programi.program(f["vrsta"])
    if ime not in programi.ucitaj(mapa):
        raise programi.Greska("%s is not connected yet." % programi.NAZIV[ime])
    with BRAVA:
        l = [z for z in svi(mapa) if (z["naslov"]["id"], z["korisnik"]) != (f["id"], k["id"])]
        if sum(z["ceka"] for z in l if z["korisnik"] == k["id"]) >= NAJVISE:
            raise programi.Greska("You already have %d open requests." % NAJVISE)
        spremi(mapa, l + [{"naslov": f, "korisnik": k["id"], "ceka": True, "kad": int(time.time())}])


def odluci(mapa, i, odobri):
    with BRAVA:
        l = svi(mapa)
        ovi = [z for z in l if z["naslov"]["id"] == i and z["ceka"]]
        if not ovi:
            raise programi.Greska("This request is no longer open.")
        if odobri:
            dodaj(mapa, ovi[0]["naslov"])
        else:
            for z in ovi:
                z["ceka"] = False
            spremi(mapa, l)
