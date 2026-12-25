"""Korisnici, lozinke i prijave. Izgubljena lozinka: python3 korisnici.py <mapa s podacima> <korisničko ime>"""
import getpass, hashlib, hmac, json, os, re, secrets, sys, threading, time

CIJENA = (2 ** 15, 8, 3)  # scrypt n, r, p
TRAJE = 30 * 86400
NAJKRACA = 10
BRAVA, RACUN = threading.RLock(), threading.Lock()  # RACUN: lozinke se računaju jedna po jedna, da ne potroše memoriju
pokusaji = {}


class Greska(Exception):
    """Poruka koju vidi korisnik."""


def ucitaj(mapa, ime, inace):
    try:
        with open(os.path.join(mapa, ime), encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return inace


def spremi(mapa, ime, d):
    put = os.path.join(mapa, ime)
    with open(os.open(put + ".novo", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False)
    if os.name == "posix" and os.getuid() == 0:  # naredba za izgubljenu lozinku radi kao root
        m = os.stat(mapa)
        os.chown(put + ".novo", m.st_uid, m.st_gid)
    os.replace(put + ".novo", put)


def svi(mapa):
    return ucitaj(mapa, "korisnici.json", [])


def racunaj(lozinka, sol, n, r, p):
    with RACUN:
        return hashlib.scrypt(lozinka.encode(), salt=bytes.fromhex(sol), n=n, r=r, p=p, maxmem=2 ** 27, dklen=32).hex()


def zapis(lozinka):
    if not isinstance(lozinka, str) or not NAJKRACA <= len(lozinka) <= 200:
        raise Greska("The password must have at least %d characters." % NAJKRACA)
    sol = secrets.token_hex(16)
    return [sol, racunaj(lozinka, sol, *CIJENA), *CIJENA]


def tocna(zapisano, lozinka):
    sol, h, n, r, p = zapisano
    return hmac.compare_digest(h, racunaj(lozinka[:200], sol, n, r, p))


def novi(mapa, ime, lozinka, dodaje, admin=False):
    if not isinstance(ime, str) or not re.fullmatch(r"[\w.@-]{2,32}", ime := ime.strip()):
        raise Greska("The username must have 2 to 32 letters or digits, without spaces.")
    z = zapis(lozinka)
    with BRAVA:
        k = svi(mapa)
        if admin and k:
            raise Greska("The first account already exists.")
        if any(x["ime"].casefold() == ime.casefold() for x in k):
            raise Greska("This username is already taken.")
        if len(k) >= 100:
            raise Greska("There are too many users.")
        n = {"id": secrets.token_hex(6), "ime": ime, "lozinka": z, "admin": admin, "dodaje": admin or dodaje is True, "kljuc": secrets.token_hex(16)}
        if admin:  # lista iz vremena bez prijave pripada prvom računu
            stara = os.path.join(mapa, "moja.json")
            if os.path.exists(stara):
                os.replace(stara, os.path.join(mapa, lista(n)))
        spremi(mapa, "korisnici.json", k + [n])
    return n


def lista(k):
    return "moja-%s.json" % k["id"]


def javno(k):
    return {"id": k["id"], "name": k["ime"], "admin": k["admin"], "canAdd": k["dodaje"]}


def prijavi(mapa, ime, lozinka):
    if not isinstance(ime, str) or not isinstance(lozinka, str):
        raise ValueError
    tko = ime.strip().casefold()[:64]
    with BRAVA:  # pokušaj se broji prije provjere, pa ni istodobni pokušaji ne prolaze mimo brojača
        n, do = pokusaji.get(tko, (0, 0))
        if time.monotonic() < do:
            raise Greska("Too many attempts. Try again in a minute.")
        if len(pokusaji) > 1000:
            pokusaji.clear()
        pokusaji[tko] = (0, time.monotonic() + 60) if n >= 4 else (n + 1, 0)
    k = next((x for x in svi(mapa) if x["ime"].casefold() == tko), None)
    # i za nepoznato ime računa se jednako dugo
    if not tocna(k["lozinka"] if k else ["00", "", *CIJENA], lozinka) or not k:
        raise Greska("The username or password is not correct.")
    with BRAVA:
        pokusaji.pop(tko, None)
    return k


def otisak(t):
    return hashlib.sha256(t.encode()).hexdigest()


def otvori(mapa, k):
    t = secrets.token_urlsafe(32)
    with BRAVA:
        s = {o: v for o, v in ucitaj(mapa, "prijave.json", {}).items() if v[1] > time.time()}
        s[otisak(t)] = [k["id"], int(time.time()) + TRAJE]
        spremi(mapa, "prijave.json", s)
    return t


def zatvori(mapa, tko=None, token=None, osim=None):
    """Prekida jednu prijavu (token) ili sve prijave korisnika (tko), osim zadane."""
    with BRAVA:
        s = ucitaj(mapa, "prijave.json", {})
        spremi(mapa, "prijave.json", {o: v for o, v in s.items() if not (token and o == otisak(token) or tko and v[0] == tko and not (osim and o == otisak(osim)))})


def iz_prijave(mapa, token):
    v = ucitaj(mapa, "prijave.json", {}).get(otisak(token)) if token else None
    return next((k for k in svi(mapa) if k["id"] == v[0]), None) if v and v[1] > time.time() else None


def iz_kljuca(mapa, kljuc):
    return next((k for k in svi(mapa) if hmac.compare_digest(k["kljuc"], kljuc)), None)


def izmijeni(mapa, i, **polja):
    with BRAVA:
        k = svi(mapa)
        next(x for x in k if x["id"] == i).update(polja)
        spremi(mapa, "korisnici.json", k)


def nova_lozinka(mapa, i, lozinka, osim=None):
    izmijeni(mapa, i, lozinka=zapis(lozinka))
    zatvori(mapa, tko=i, osim=osim)


def upravljaj(mapa, d):
    """Naredbe administratora. Njegov se račun ne može ukloniti."""
    if d["action"] == "add":
        novi(mapa, d["name"], d["password"], d.get("canAdd"))
    else:
        k = next((k for k in svi(mapa) if k["id"] == d["id"] and not k["admin"]), None)
        if not k:
            raise ValueError
        if d["action"] == "remove":
            with BRAVA:
                spremi(mapa, "korisnici.json", [x for x in svi(mapa) if x["id"] != k["id"]])
                zatvori(mapa, tko=k["id"])
                try:
                    os.remove(os.path.join(mapa, lista(k)))
                except FileNotFoundError:
                    pass
        elif d["action"] == "password":
            nova_lozinka(mapa, k["id"], d["password"])
        elif d["action"] == "rights" and isinstance(d["canAdd"], bool):
            izmijeni(mapa, k["id"], dodaje=d["canAdd"])
        else:
            raise ValueError
    return [javno(k) for k in svi(mapa)]


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    tko = next((k for k in svi(sys.argv[1]) if k["ime"].casefold() == sys.argv[2].casefold()), None)
    if not tko:
        sys.exit("There is no user with this name.")
    try:
        nova_lozinka(sys.argv[1], tko["id"], getpass.getpass("New password: "))
    except Greska as e:
        sys.exit(str(e))
    print("The password has been changed.")
