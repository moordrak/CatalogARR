import functools, json, os, tempfile, threading, time, unittest, urllib.error, urllib.request
import korisnici, web

L = "probna-lozinka"


class Test(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory(); self.addCleanup(t.cleanup); self.mapa = t.name
        korisnici.CIJENA = (2, 1, 1); korisnici.pokusaji.clear()
        f = lambda i: {"id": i, "naslov": i, "godina": 2000}
        with open(os.path.join(t.name, "filmovi.json"), "w", encoding="utf-8") as d:
            json.dump({"osvjezeno": "x", "greske": [], "film": {"rang": [f("tt1"), f("tt2")]}, "serija": {"rang": []}}, d)
        self.s = web.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(web.Stranica, mapa=t.name))
        threading.Thread(target=self.s.serve_forever, kwargs={"poll_interval": .02}, daemon=True).start()
        self.addCleanup(self.s.server_close); self.addCleanup(self.s.shutdown)

    def pitaj(self, put, d=None, tko=None, **z):
        """tko: {'c': kolačić}; prijava ga upiše."""
        tko = {} if tko is None else tko
        r = urllib.request.Request("http://127.0.0.1:%d%s" % (self.s.server_port, put), None if d is None else json.dumps(d).encode(), {"Content-Type": "application/json", "Cookie": tko.get("c", ""), **z})
        try:
            with urllib.request.urlopen(r, timeout=5) as o:
                if c := o.headers.get("Set-Cookie"):
                    tko.update(c=c.split(";")[0], cijeli=c)
                return o.status, json.load(o)
        except urllib.error.HTTPError as e:
            with e:
                return e.code, json.load(e)

    def dvoje(self):
        a, b = {}, {}
        self.pitaj("/setup", {"name": "Ana", "password": L}, a)
        self.id = self.pitaj("/users", {"action": "add", "name": "Ivo", "password": L}, a)[1][1]["id"]
        self.pitaj("/login", {"name": "ivo", "password": L}, b)
        return a, b

    def test_bez_prijave(self):
        self.assertEqual(self.pitaj("/session")[1], {"setup": True, "user": None})
        self.dvoje()
        self.assertEqual(self.pitaj("/session")[1], {"setup": False, "user": None})
        for put in ("/filmovi.json", "/library", "/programs", "/users"):
            self.assertEqual(self.pitaj(put)[0], 401, put)
        for put in web.NAREDBE - {"/setup", "/login"}:
            self.assertEqual(self.pitaj(put, {"x": 1})[0], 401, put)
        self.assertEqual(self.pitaj("/filmovi.json", tko={"c": "catalogarr=krivo"})[0], 401)
        self.assertEqual(self.pitaj("/list/top.json")[0], 200)
        for put in ("/list/my-list.json", "/lista/moja.json", "/list/%s/my-list.json" % ("0" * 32)):
            self.assertEqual(self.pitaj(put)[0], 404, put)
        self.assertEqual(self.pitaj("/setup", {"name": "Uljez", "password": L})[0], 422)
        self.assertEqual(len(korisnici.svi(self.mapa)), 2)

    def test_svatko_svoju_listu(self):
        with open(os.path.join(self.mapa, "moja.json"), "w") as f:
            json.dump([{"id": "tt2", "naslov": "stari odabir"}], f)
        a, b = self.dvoje()
        self.pitaj("/moja", {"dodaj": ["tt1"]}, b)
        self.assertEqual([[f["id"] for f in self.pitaj("/filmovi.json", tko=x)[1]["moja"]] for x in (a, b)], [["tt2"], ["tt1"]])
        k = [self.pitaj("/session", tko=x)[1]["user"]["listKey"] for x in (a, b)]
        self.assertEqual([self.pitaj("/list/%s/my-list.json" % x)[1][0]["imdb_id"] for x in k], ["tt2", "tt1"])

    def test_prava(self):
        a, b = self.dvoje()
        for put in web.ADMINOVO:
            self.assertEqual(self.pitaj(put, {"action": "remove", "id": "x"}, b)[0], 403, put)
        for put in ("/programs", "/users"):
            self.assertEqual(self.pitaj(put, tko=b)[0], 403, put)
        self.assertEqual(self.pitaj("/add", {"id": "tt1"}, b)[0], 403)
        self.pitaj("/users", {"action": "rights", "id": self.id, "canAdd": True}, a)
        self.assertEqual(self.pitaj("/add", {"id": "tt1"}, b)[0], 422)  # smije, ali Radarr nije povezan
        d = json.dumps(self.pitaj("/users", tko=a)[1])
        for k in korisnici.svi(self.mapa):
            self.assertNotIn(k["kljuc"], d); self.assertNotIn(k["lozinka"][1], d)
        self.assertNotIn(L, open(os.path.join(self.mapa, "korisnici.json")).read())
        admin = korisnici.svi(self.mapa)[0]["id"]
        for d in ({"action": "remove", "id": admin}, {"action": "x", "id": self.id}, {"action": "rights", "id": self.id, "canAdd": 1}, {"action": "remove"}, []):
            self.assertEqual(self.pitaj("/users", d, a)[0], 400, d)

    def test_prijava(self):
        a, b = self.dvoje()
        self.assertIn("HttpOnly; SameSite=Lax", a["cijeli"]); self.assertNotIn("Secure", a["cijeli"])
        c = {}; self.pitaj("/login", {"name": "Ana", "password": L}, c, **{"X-Forwarded-Proto": "https"}); self.assertIn("; Secure", c["cijeli"])
        self.pitaj("/logout", {"x": 1}, dict(c)); self.assertEqual(self.pitaj("/filmovi.json", tko=c)[0], 401)
        self.assertEqual(self.pitaj("/filmovi.json", tko=a)[0], 200)
        self.assertEqual(self.pitaj("/login", {"name": "Ana", "password": 5})[0], 400)
        r = [self.pitaj("/login", {"name": n, "password": "kriva"})[1]["error"] for n in ("Ivo", "nema")]
        self.assertEqual(r[0], r[1])
        for _ in range(4):
            self.pitaj("/login", {"name": "IVO", "password": "kriva"})
        self.assertIn("Too many", self.pitaj("/login", {"name": "ivo", "password": L})[1]["error"])
        self.assertEqual(self.pitaj("/login", {"name": "Ana", "password": L})[0], 200)
        s = korisnici.ucitaj(self.mapa, "prijave.json", {}); korisnici.spremi(self.mapa, "prijave.json", {o: [v[0], time.time() - 1] for o, v in s.items()})
        self.assertEqual(self.pitaj("/filmovi.json", tko=a)[0], 401)

    def test_lozinke(self):
        a, b = self.dvoje(); b2 = {}; self.pitaj("/login", {"name": "Ivo", "password": L}, b2)
        self.assertEqual(self.pitaj("/password", {"old": "kriva", "new": "nova-lozinka-1"}, b)[0], 422)
        self.assertEqual(self.pitaj("/password", {"old": L, "new": "kratka"}, b)[0], 422)
        self.assertEqual(self.pitaj("/password", {"old": L, "new": "nova-lozinka-1"}, b)[0], 200)
        self.assertEqual([self.pitaj("/filmovi.json", tko=x)[0] for x in (a, b, b2)], [200, 200, 401])
        self.pitaj("/users", {"action": "password", "id": self.id, "password": "nova-lozinka-2"}, a)
        self.assertEqual(self.pitaj("/filmovi.json", tko=b)[0], 401)
        self.assertEqual(self.pitaj("/login", {"name": "Ivo", "password": "nova-lozinka-2"}, b)[0], 200)
        for d in ({"name": "ANA", "password": L}, {"name": "a b", "password": L}, {"name": "x", "password": L}, {"name": "Eva", "password": "kratka"}):
            self.assertEqual(self.pitaj("/users", {"action": "add", **d}, a)[0], 422, d)
        self.pitaj("/moja", {"dodaj": ["tt1"]}, b)
        self.assertEqual(len(self.pitaj("/users", {"action": "remove", "id": self.id}, a)[1]), 1)
        self.assertEqual(self.pitaj("/filmovi.json", tko=b)[0], 401)
        self.assertFalse(os.path.exists(os.path.join(self.mapa, "moja-%s.json" % self.id)))


if __name__ == "__main__":
    unittest.main()
