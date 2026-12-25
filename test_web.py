import functools, json, os, tempfile, threading, unittest, urllib.error, urllib.request
import korisnici, web


class Test(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory(); self.addCleanup(t.cleanup); self.mapa = t.name
        f = lambda i: {"id": i, "naslov": "Č " + i, "godina": 2000}
        with open(os.path.join(t.name, "filmovi.json"), "w", encoding="utf-8") as d:
            json.dump({"osvjezeno": "x", "greske": [], "film": {"rang": [f("tt1"), f("tt2")], "popularni": [], "uskoro": [f("tt3")]},
                       "serija": {"rang": [{**f("tt5"), "tvdb": "55"}, f("tt6")], "popularni": [], "uskoro": []}, "kriticari": {"afi": [{**f("tt7"), "mjesto": 1}, {**f("tt9"), "vrsta": "serija", "tvdb": 99}], "nepoznata": [f("tt8")]}}, d)
        self.s = web.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(web.Stranica, mapa=t.name))
        threading.Thread(target=self.s.serve_forever, daemon=True).start()
        self.addCleanup(self.s.server_close); self.addCleanup(self.s.shutdown)
        korisnici.CIJENA = (2, 1, 1); korisnici.pokusaji.clear()
        self.kolacic = None; self.pitaj("/setup", {"name": "prvi", "password": "probna-lozinka"})
        self.moja = "/list/%s/" % self.pitaj("/session")[1]["user"]["listKey"]

    def pitaj(self, put, d=None, tip="application/json"):
        r = urllib.request.Request("http://127.0.0.1:%d%s" % (self.s.server_port, put), None if d is None else json.dumps(d).encode(), {"Content-Type": tip, "Cookie": self.kolacic or ""})
        try:
            with urllib.request.urlopen(r, timeout=5) as o:
                self.kolacic = (o.headers.get("Set-Cookie") or "").split(";")[0] or self.kolacic
                return o.status, json.load(o)
        except urllib.error.HTTPError as e:
            e.close(); return e.code, None

    def test_izvoz(self):
        self.assertEqual(self.pitaj("/lista/top.json")[1], [{"title": "Č tt1", "imdb_id": "tt1"}, {"title": "Č tt2", "imdb_id": "tt2"}])
        self.assertEqual(self.pitaj(self.moja + "my-list.json"), (200, []))
        self.assertEqual(self.pitaj("/lista/nema.json")[0], 404)
        self.assertEqual(self.pitaj("/lista/../moja.json")[0], 404)

    def test_kriticari(self):
        self.assertEqual(self.pitaj("/lista/afi.json")[1], [{"title": "Č tt7", "imdb_id": "tt7"}])
        self.assertEqual(self.pitaj("/lista/nepoznata.json")[0], 404)
        self.assertEqual([f["id"] for f in self.pitaj("/moja", {"dodaj": ["tt7"], "makni": []})[1]] or None, ["tt7"])
        self.pitaj("/moja", {"dodaj": ["tt9"], "makni": []})
        self.assertEqual(self.pitaj(self.moja + "my-list.json")[1], [{"title": "Č tt7", "imdb_id": "tt7"}])
        self.assertEqual(self.pitaj(self.moja + "series-my-list.json")[1], [{"title": "Č tt9", "tvdbId": 99, "imdbId": "tt9"}])

    def test_engleske_adrese(self):
        self.pitaj("/moja", {"dodaj": ["tt1", "tt5"]})
        for en, hr in web.ENGLESKI.items():
            osobna = self.moja[5:] if hr in web.OSOBNE else "/"
            self.assertEqual(self.pitaj("/list%s%s.json" % (osobna, en)), self.pitaj("/lista%s%s.json" % (osobna, hr)))
            self.assertEqual(self.pitaj("/list%s%s.json" % (osobna, en))[0], 200)
        self.assertEqual(len(self.pitaj("/list/top.json")[1]), 2)
        self.assertEqual(self.pitaj("/list/nema.json")[0], 404)
        p = self.pitaj("/postavke", {"top": 250, "serije_top": 250, "liste": [{"naziv": "Popular", "broj": 5}]})[1]
        self.assertEqual(p["liste"][0]["id"], "popular-2")

    def test_odabir(self):
        self.pitaj("/moja", {"dodaj": ["tt3", "tt1", "tt999"]})
        self.assertEqual([f["imdb_id"] for f in self.pitaj(self.moja + "my-list.json")[1]], ["tt3", "tt1"])
        self.pitaj("/moja", {"makni": ["tt3"]})
        self.assertEqual([f["id"] for f in self.pitaj("/filmovi.json")[1]["moja"]], ["tt1"])

    def test_serije(self):
        self.assertEqual(self.pitaj("/lista/serije-top.json")[1], [{"title": "Č tt5", "tvdbId": 55, "imdbId": "tt5"}])
        self.pitaj("/moja", {"dodaj": ["tt5", "tt1"]})
        self.assertEqual([f["imdb_id"] for f in self.pitaj(self.moja + "my-list.json")[1]], ["tt1"])
        self.assertEqual([f["tvdbId"] for f in self.pitaj(self.moja + "series-my-list.json")[1]], [55])

    def test_postavke(self):
        rang = [{"id": "tt%d" % i, "naslov": "F", "godina": 1950 + i % 70, "zanrovi": ["Horror" if i % 2 else "Drama"]} for i in range(3000)]
        with open(os.path.join(self.mapa, "filmovi.json"), "w", encoding="utf-8") as d:
            json.dump({"osvjezeno": "x", "greske": [], "film": {"rang": rang}, "serija": {"rang": rang[::-1]}}, d)
        n = lambda ime: len(self.pitaj("/lista/%s.json" % ime)[1])
        self.assertEqual(n("top"), 250)
        kod, p = self.pitaj("/postavke", {"top": 600, "serije_top": 300, "liste": [{"naziv": "Top 100 Đačkih horora!", "broj": 100, "zanr": "Horror", "od": 2000, "do": None}, {"naziv": "Top", "broj": 500, "vrsta": "serija"}]})
        self.assertEqual((kod, [l["id"] for l in p["liste"]]), (200, ["top-100-dackih-horora", "top-2"]))
        self.assertEqual((n("top"), n("serije-top"), n("top-100-dackih-horora")), (600, 0, 100))
        for f in self.pitaj("/filmovi.json")[1]["liste"]["top-100-dackih-horora"]:
            self.assertTrue(f["godina"] >= 2000 and f["zanrovi"] == ["Horror"])
        d = self.pitaj("/filmovi.json")[1]["liste"]
        self.assertEqual((len(d["serije-top"]), len(d["top-2"]), d["top-2"][0]["id"]), (300, 500, "tt2999"))
        p["liste"][0].update(naziv="Novo ime", vrsta="serija")  # adresa i vrsta ostaju iste
        self.assertEqual([(l["id"], l["vrsta"]) for l in self.pitaj("/postavke", p)[1]["liste"]], [("top-100-dackih-horora", "film"), ("top-2", "serija")])
        ok = {"naziv": "A", "broj": 10}
        for lose in ({"top": 9}, {"top": 1001}, {"top": "300"}, {"top": True}, {"liste": None}, {"liste": [ok] * 21}, {"liste": [{**ok, "naziv": " "}]}, {"liste": [{**ok, "broj": 0}]},
                     {"liste": [{**ok, "id": "moja"}]}, {"liste": [{**ok, "id": "../x"}]}, {"liste": [{**ok, "od": 2000, "do": 1990}]}, {"liste": ["x"]}, {"serije_top": 5}, {"liste": [{**ok, "vrsta": "x"}]}, {"liste": [{**ok, "id": "serije-top"}]}):
            self.assertEqual(self.pitaj("/postavke", {"top": 250, "serije_top": 250, "liste": [], **lose})[0], 400, lose)
        self.assertEqual(self.pitaj("/postavke", {})[0], 400)
        self.assertEqual(n("top"), 600)
        self.pitaj("/postavke", {"top": 250, "serije_top": 250, "liste": []})
        self.assertEqual(self.pitaj("/lista/top-2.json")[0], 404)

    def test_redoslijed(self):
        o = {"top": 250, "serije_top": 250, "liste": [{"naziv": "Moja prva", "broj": 5}]}
        self.assertEqual(self.pitaj("/postavke", o)[1]["redoslijed"], [])
        o["liste"][0]["id"] = "moja-prva"
        self.assertEqual(self.pitaj("/postavke", {**o, "redoslijed": ["uskoro", "moja-prva", "nema", "top", "top"]})[1]["redoslijed"], ["uskoro", "moja-prva", "top"])
        self.assertEqual(self.pitaj("/filmovi.json")[1]["postavke"]["redoslijed"], ["uskoro", "moja-prva", "top"])
        self.assertEqual(self.pitaj("/postavke", {**o, "liste": [], "redoslijed": ["moja-prva", "afi"]})[1]["redoslijed"], ["afi"])
        for lose in (None, "top", [1], ["a"] * 101):
            self.assertEqual(self.pitaj("/postavke", {**o, "redoslijed": lose})[0], 400)

    def test_losi_zahtjevi(self):
        for d, tip in (({"dodaj": ["tt1"]}, "text/plain"), ({"dodaj": "tt1"}, "application/json"), ([], "application/json"), ({"dodaj": [1]}, "application/json")):
            self.assertEqual(self.pitaj("/moja", d, tip)[0], 400)
        self.assertEqual(self.pitaj(self.moja + "my-list.json")[1], [])


if __name__ == "__main__":
    unittest.main()
