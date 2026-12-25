import functools, json, os, tempfile, threading, unittest, urllib.error, urllib.parse, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import korisnici, programi, web

KLJUC = "probnikljuc"


class Lazni(BaseHTTPRequestHandler):
    """Radarr ili Sonarr u memoriji."""
    def odgovori(self, d, kod=200):
        b = d if isinstance(d, bytes) else json.dumps(d).encode()
        self.send_response(kod)
        if kod == 302:
            self.send_header("Location", self.server.kamo)
        self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)

    def do_GET(self):
        s = self.server; u = urllib.parse.urlsplit(self.path); q = dict(urllib.parse.parse_qsl(u.query)); put = u.path.replace("/api/v3/", "")
        s.kljucevi.append(self.headers.get("X-Api-Key"))
        if s.kamo:
            return self.odgovori({}, 302)
        if s.html:
            return self.odgovori(b"<html>")
        if self.headers.get("X-Api-Key") != KLJUC:
            return self.odgovori({}, 401)
        if put == "movie/lookup/imdb":
            return self.odgovori(next((m for m in s.zbirka if m.get("imdbId") == q["imdbId"]), {"title": "F", "tmdbId": 7, "imdbId": q["imdbId"], "path": "/krivo"}) if q["imdbId"] != "tt2" else {"message": "x"}, 200 if q["imdbId"] != "tt2" else 404)
        if put == "series/lookup":
            return self.odgovori([{"title": "krivi", "tvdbId": 1}, {"title": "S", "tvdbId": 55, "imdbId": "tt5"}])
        self.odgovori({"system/status": {"appName": s.ime, "version": "9"}, "qualityprofile": [{"id": 1, "name": "HD"}, {"id": 4, "name": "4K"}], "rootfolder": s.mape, "tag": s.oznake, "movie": s.zbirka, "series": s.zbirka}[put])

    def do_POST(self):
        d = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.server.odbij:
            return self.odgovori([{"errorMessage": "No space"}], 400)
        if self.path.endswith("/tag"):
            self.server.oznake.append({**d, "id": 20 + len(self.server.oznake)}); return self.odgovori(self.server.oznake[-1], 201)
        self.server.dodano.append(d); self.odgovori({**d, "id": 9}, 201)

    def log_message(self, *a):
        pass


class Test(unittest.TestCase):
    def posluzi(self, h, **k):
        s = ThreadingHTTPServer(("127.0.0.1", 0), h); s.__dict__.update(k)
        threading.Thread(target=s.serve_forever, kwargs={"poll_interval": .02}, daemon=True).start()
        self.addCleanup(s.server_close); self.addCleanup(s.shutdown)
        s.url = "http://127.0.0.1:%d" % s.server_port
        return s

    def lazni(self, ime, zbirka=()):
        return self.posluzi(Lazni, ime=ime, zbirka=list(zbirka), oznake=[{"id": 3, "label": "ana"}], dodano=[], kljucevi=[], kamo="", html=False, odbij=False, mape=[{"path": "/a"}, {"path": "/b"}])

    def setUp(self):
        t = tempfile.TemporaryDirectory(); self.addCleanup(t.cleanup); self.mapa = t.name
        f = lambda i, **k: {"id": i, "naslov": i, "godina": 2000, **k}
        with open(os.path.join(t.name, "filmovi.json"), "w", encoding="utf-8") as d:
            json.dump({"osvjezeno": "x", "greske": [], "film": {"rang": [f("tt1"), f("tt2"), f("tt3")]}, "serija": {"rang": [f("tt5", tvdb="55"), f("tt6", tvdb=66)]}}, d)
        self.r = self.lazni("Radarr", [{"id": 1, "imdbId": "tt3", "tmdbId": 3, "hasFile": True}, {"id": 2, "imdbId": "tt4", "tmdbId": 4, "hasFile": False}, {"id": 3, "tmdbId": 5}])
        self.s = self.lazni("Sonarr", [{"id": 1, "tvdbId": 66, "statistics": {"episodeFileCount": 3, "percentOfEpisodes": 40.0}}, {"id": 2, "tvdbId": 77, "imdbId": "tt7", "statistics": {"episodeFileCount": 3, "percentOfEpisodes": 100.0}}, {"id": 3, "tvdbId": 88}])
        self.w = self.posluzi(functools.partial(web.Stranica, mapa=t.name))
        korisnici.CIJENA = (2, 1, 1); korisnici.pokusaji.clear()
        self.kolacic = None; self.pitaj("/setup", {"name": "prvi", "password": "probna-lozinka"})

    def pitaj(self, put, d=None, tip="application/json"):
        r = urllib.request.Request(self.w.url + put, None if d is None else json.dumps(d).encode(), {"Content-Type": tip, "Cookie": self.kolacic or ""})
        try:
            with urllib.request.urlopen(r, timeout=5) as o:
                self.kolacic = (o.headers.get("Set-Cookie") or "").split(";")[0] or self.kolacic
                return o.status, json.load(o)
        except urllib.error.HTTPError as e:
            with e:
                return e.code, json.load(e)

    def spoji(self, s, **k):
        return self.pitaj("/programs", {"program": s.ime.lower(), "url": s.url + "/", "key": KLJUC, **k})

    def test_veza(self):
        self.assertEqual(self.pitaj("/programs"), (200, {"radarr": {}, "sonarr": {}}))
        self.assertEqual(self.pitaj("/library"), (200, {}))
        kod, d = self.spoji(self.r, profile=4, folder="/b", search=False)
        self.assertEqual((kod, d), (200, {"url": self.r.url, "profile": 4, "folder": "/b", "search": False, "version": "9", "profiles": [{"id": 1, "name": "HD"}, {"id": 4, "name": "4K"}], "folders": ["/a", "/b"]}))
        self.assertEqual(self.spoji(self.s, profile=99, folder="/nema")[1]["profile"], 1)
        self.assertEqual(self.pitaj("/programs", {"program": "radarr", "url": self.r.url, "key": "", "profile": 1})[1]["profile"], 1)  # isti url, spremljeni ključ
        for put in ("/programs", "/library", "/filmovi.json"):
            self.assertNotIn(KLJUC, json.dumps(self.pitaj(put)))
        self.assertEqual(self.pitaj("/programs", {"program": "radarr", "url": ""}), (200, {}))
        self.assertEqual(list(programi.ucitaj(self.mapa)), ["sonarr"])
        if os.name == "posix":
            self.assertEqual(os.stat(os.path.join(self.mapa, "programi.json")).st_mode & 0o777, 0o600)

    def test_kljuc_ne_bjezi(self):
        self.spoji(self.r)
        drugi = self.lazni("Radarr")
        self.assertEqual(self.pitaj("/programs", {"program": "radarr", "url": drugi.url, "key": ""})[0], 422)
        self.assertEqual(drugi.kljucevi, [])
        ovaj = self.lazni("Radarr"); ovaj.kamo = drugi.url + "/api/v3/system/status"
        self.assertIn("redirects", self.spoji(ovaj)[1]["error"])
        self.assertEqual(drugi.kljucevi, [])
        self.assertEqual(programi.ucitaj(self.mapa)["radarr"]["url"], self.r.url)

    def test_greske(self):
        self.assertIn("API key", self.spoji(self.r, key="krivi")[1]["error"])
        self.assertIn("There is no Radarr", self.pitaj("/programs", {"program": "radarr", "url": self.s.url, "key": KLJUC})[1]["error"])
        self.r.html = True; self.assertIn("not found", self.spoji(self.r)[1]["error"]); self.r.html = False
        self.r.mape = []; self.assertIn("root folder", self.spoji(self.r)[1]["error"])
        for url in ("ftp://x", "http://", "http://a:b@c", "http://x?y=1", "http://x:abc", "http://ž"):
            self.assertEqual(self.spoji(self.r, url=url)[0], 422, url)
        self.assertIn("did not respond", self.spoji(self.r, url="http://127.0.0.1:1")[1]["error"])
        for d in ({"program": "x", "url": "a"}, {"program": "radarr"}, {"program": "radarr", "url": 5}, []):
            self.assertEqual(self.pitaj("/programs", d)[0], 400, d)
        self.assertEqual(self.pitaj("/programs", {"program": "radarr", "url": ""}, "text/plain")[0], 400)
        self.assertEqual(programi.ucitaj(self.mapa), {})

    def test_zbirka(self):
        self.spoji(self.r); self.spoji(self.s)
        self.assertEqual(self.pitaj("/library")[1], {"radarr": {"titles": {"tt3": "have", "tt4": "added"}}, "sonarr": {"titles": {"66": "partial", "77": "have", "tt7": "have", "88": "added"}}})
        self.r.shutdown(); self.r.server_close(); programi.zapamceno.clear()
        d = self.pitaj("/library")[1]
        self.assertIn("did not respond", d["radarr"]["error"]); self.assertEqual(len(d["sonarr"]["titles"]), 4)

    def test_dodavanje(self):
        self.assertIn("not connected", self.pitaj("/add", {"id": "tt1"})[1]["error"])
        self.spoji(self.r, profile=4, folder="/b", search=False); self.spoji(self.s)
        self.pitaj("/library")
        self.assertEqual(self.pitaj("/add", {"id": "tt1"}), (200, {"state": "added"}))
        self.assertEqual(self.r.dodano, [{"title": "F", "tmdbId": 7, "imdbId": "tt1", "qualityProfileId": 4, "rootFolderPath": "/b", "monitored": True, "tags": [21], "minimumAvailability": "released", "addOptions": {"searchForMovie": False}}])
        self.assertEqual(self.pitaj("/library")[1]["radarr"]["titles"]["tt1"], "added")
        self.assertEqual(self.pitaj("/add", {"id": "tt5"})[1], {"state": "added"})
        self.assertEqual({k: self.s.dodano[0][k] for k in ("tvdbId", "rootFolderPath", "addOptions")}, {"tvdbId": 55, "rootFolderPath": "/a", "addOptions": {"monitor": "all", "searchForMissingEpisodes": True}})
        self.assertEqual(self.pitaj("/add", {"id": "tt3"})[1], {"state": "have"})  # već je u Radarru
        self.assertEqual(len(self.r.dodano), 1)
        self.assertIn("could not find", self.pitaj("/add", {"id": "tt2"})[1]["error"])
        self.assertIn("could not find", self.pitaj("/add", {"id": "tt6"})[1]["error"])
        self.assertEqual(self.pitaj("/add", {"id": "tt999"})[0], 400)
        self.r.odbij = True; self.assertIn("No space", self.pitaj("/add", {"id": "tt1"})[1]["error"])

    def test_zahtjevi(self):
        self.spoji(self.r); self.spoji(self.s); admin = self.kolacic; tko = {}
        for n in ("Ana", "Žac.Đ"):
            self.kolacic = admin; self.pitaj("/users", {"action": "add", "name": n, "password": "probna-lozinka"})
            self.pitaj("/login", {"name": n, "password": "probna-lozinka"}); tko[n] = self.kolacic

        def kao(k, action=None, i=None):
            self.kolacic = k
            return self.pitaj("/requests", {"action": action, "id": i} if action else None)
        a, z = tko["Ana"], tko["Žac.Đ"]
        self.assertEqual(self.pitaj("/add", {"id": "tt1"})[0], 403)
        self.assertEqual(kao(a, "send", "tt1")[1][0]["state"], "waiting"); kao(a, "send", "tt1"); kao(z, "send", "tt1"); kao(z, "send", "tt5")
        self.assertEqual([(x["title"]["id"], x["users"]) for x in kao(admin)[1]], [("tt1", ["Ana", "Žac.Đ"]), ("tt5", ["Žac.Đ"])])
        self.assertEqual([x["title"]["id"] for x in kao(a)[1]], ["tt1"]); self.assertNotIn("users", kao(a)[1][0])
        for d in ("approve", "decline"):
            self.assertEqual(kao(a, d, "tt1")[0], 403)
        self.assertEqual(self.r.dodano, [])
        self.r.odbij = True; self.assertEqual(kao(admin, "approve", "tt1")[0], 422); self.assertEqual(len(kao(admin)[1]), 2); self.r.odbij = False
        self.assertEqual(len(kao(admin, "approve", "tt1")[1]), 1)
        self.assertEqual([o["label"] for o in self.r.oznake], ["ana", "zac-d"]); self.assertEqual(self.r.dodano[0]["tags"], [3, 21])
        self.assertEqual(kao(a)[1], []); self.assertEqual(kao(admin, "approve", "tt1")[0], 422)
        kao(admin, "decline", "tt5"); self.assertEqual(kao(z)[1][0]["state"], "declined"); self.assertEqual(kao(admin)[1], []); self.assertEqual(self.s.dodano, [])
        kao(z, "send", "tt5"); self.kolacic = admin; self.pitaj("/add", {"id": "tt5"})  # administrator dodaje sam, a zahtjev se zatvara
        self.assertEqual([o["label"] for o in self.s.oznake], ["ana", "prvi", "zac-d"]); self.assertEqual(kao(z)[1], [])
        kao(a, "send", "tt2"); self.assertEqual(kao(a, "cancel", "tt2")[1], []); kao(a, "send", "tt2")
        for d in (("x", "tt1"), ("send", "tt999"), ("send", []), ("cancel", None)):
            self.assertEqual(kao(a, *d)[0], 400, d)
        self.kolacic = admin; self.pitaj("/users", {"action": "remove", "id": next(u["id"] for u in self.pitaj("/users")[1] if u["name"] == "Ana")})
        self.assertEqual(kao(admin)[1], [])
        self.pitaj("/programs", {"program": "radarr", "url": ""}); self.assertIn("not connected", kao(z, "send", "tt1")[1]["error"])


if __name__ == "__main__":
    unittest.main()
