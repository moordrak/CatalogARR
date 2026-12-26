import functools, json, os, re, tempfile, threading, unittest, urllib.error, urllib.request
from unittest import mock
import refresh, users, web


class Test(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory(); self.addCleanup(t.cleanup); self.folder = t.name
        f = lambda i: {"id": i, "title": "Č " + i, "year": 2000}
        with open(os.path.join(t.name, "titles.json"), "w", encoding="utf-8") as d:
            json.dump({"refreshed": "x", "errors": [], "film": {"ranked": [f("tt1"), f("tt2")], "popular": [], "upcoming": [f("tt3")]},
                       "series": {"ranked": [{**f("tt5"), "tvdb": "55"}, f("tt6")], "popular": [], "upcoming": []}, "critics": {"afi": [{**f("tt7"), "rank": 1}, {**f("tt9"), "kind": "series", "tvdb": 99}], "unknown": [f("tt8")]}}, d)
        self.s = web.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(web.Page, folder=t.name))
        threading.Thread(target=self.s.serve_forever, daemon=True).start()
        self.addCleanup(self.s.server_close); self.addCleanup(self.s.shutdown)
        users.COST = (2, 1, 1); users.attempts.clear()
        self.cookie = None; self.ask("/setup", {"name": "first", "password": "test-password"})
        self.my_list = "/list/%s/" % self.ask("/session")[1]["user"]["listKey"]

    def ask(self, path, d=None, content_type="application/json"):
        r = urllib.request.Request("http://127.0.0.1:%d%s" % (self.s.server_port, path), None if d is None else json.dumps(d).encode(), {"Content-Type": content_type, "Cookie": self.cookie or ""})
        try:
            with urllib.request.urlopen(r, timeout=5) as o:
                self.cookie = (o.headers.get("Set-Cookie") or "").split(";")[0] or self.cookie
                return o.status, json.load(o)
        except urllib.error.HTTPError as e:
            e.close(); return e.code, None

    def test_export(self):
        self.assertEqual(self.ask("/list/top.json")[1], [{"title": "Č tt1", "imdb_id": "tt1"}, {"title": "Č tt2", "imdb_id": "tt2"}])
        self.assertEqual(self.ask(self.my_list + "my-list.json"), (200, []))
        self.assertEqual(self.ask("/list/missing.json")[0], 404)
        self.assertEqual(self.ask("/list/../my-list.json")[0], 404)

    def test_critics(self):
        self.assertEqual(self.ask("/list/afi.json")[1], [{"title": "Č tt7", "imdb_id": "tt7"}])
        self.assertEqual(self.ask("/list/unknown.json")[0], 404)
        self.assertEqual([f["id"] for f in self.ask("/my-list", {"add": ["tt7"], "remove": []})[1]] or None, ["tt7"])
        self.ask("/my-list", {"add": ["tt9"], "remove": []})
        self.assertEqual(self.ask(self.my_list + "my-list.json")[1], [{"title": "Č tt7", "imdb_id": "tt7"}])
        self.assertEqual(self.ask(self.my_list + "series-my-list.json")[1], [{"title": "Č tt9", "tvdbId": 99, "imdbId": "tt9"}])

    def test_addresses(self):
        self.ask("/my-list", {"add": ["tt1", "tt5"]})
        for name in web.BUILT_IN - web.CRITICS:
            self.assertEqual(self.ask((self.my_list if name in web.PERSONAL else "/list/") + name + ".json")[0], 200, name)
        self.assertEqual(len(self.ask("/list/top.json")[1]), 2)
        self.assertEqual(self.ask("/list/missing.json")[0], 404)
        p = self.ask("/settings", {"top": 250, "series_top": 250, "lists": [{"name": "Popular", "count": 5}]})[1]
        self.assertEqual(p["lists"][0]["id"], "popular-2")

    def test_selection(self):
        self.ask("/my-list", {"add": ["tt3", "tt1", "tt999"]})
        self.assertEqual([f["imdb_id"] for f in self.ask(self.my_list + "my-list.json")[1]], ["tt3", "tt1"])
        self.ask("/my-list", {"remove": ["tt3"]})
        self.assertEqual([f["id"] for f in self.ask("/titles.json")[1]["mine"]], ["tt1"])

    def test_series(self):
        self.assertEqual(self.ask("/list/series-top.json")[1], [{"title": "Č tt5", "tvdbId": 55, "imdbId": "tt5"}])
        self.ask("/my-list", {"add": ["tt5", "tt1"]})
        self.assertEqual([f["imdb_id"] for f in self.ask(self.my_list + "my-list.json")[1]], ["tt1"])
        self.assertEqual([f["tvdbId"] for f in self.ask(self.my_list + "series-my-list.json")[1]], [55])

    def test_settings(self):
        ranked = [{"id": "tt%d" % i, "title": "F", "year": 1950 + i % 70, "genres": ["Horror" if i % 2 else "Drama"]} for i in range(3000)]
        with open(os.path.join(self.folder, "titles.json"), "w", encoding="utf-8") as d:
            json.dump({"refreshed": "x", "errors": [], "film": {"ranked": ranked}, "series": {"ranked": ranked[::-1]}}, d)
        n = lambda name: len(self.ask("/list/%s.json" % name)[1])
        self.assertEqual(n("top"), 250)
        code, p = self.ask("/settings", {"top": 600, "series_top": 300, "lists": [{"name": "Top 100 Žešći Horror!", "count": 100, "genre": "Horror", "from": 2000, "to": None}, {"name": "Top", "count": 500, "kind": "series"}]})
        self.assertEqual((code, [l["id"] for l in p["lists"]]), (200, ["top-100-zesci-horror", "top-2"]))
        self.assertEqual((n("top"), n("series-top"), n("top-100-zesci-horror")), (600, 0, 100))
        for f in self.ask("/titles.json")[1]["lists"]["top-100-zesci-horror"]:
            self.assertTrue(f["year"] >= 2000 and f["genres"] == ["Horror"])
        d = self.ask("/titles.json")[1]["lists"]
        self.assertEqual((len(d["series-top"]), len(d["top-2"]), d["top-2"][0]["id"]), (300, 500, "tt2999"))
        p["lists"][0].update(name="New name", kind="series")  # the address and the kind stay the same
        self.assertEqual([(l["id"], l["kind"]) for l in self.ask("/settings", p)[1]["lists"]], [("top-100-zesci-horror", "film"), ("top-2", "series")])
        ok = {"name": "A", "count": 10}
        for bad in ({"top": 9}, {"top": 1001}, {"top": "300"}, {"top": True}, {"lists": None}, {"lists": [ok] * 51}, {"lists": [{**ok, "name": " "}]}, {"lists": [{**ok, "count": 0}]},
                     {"lists": [{**ok, "id": "my-list"}]}, {"lists": [{**ok, "id": "../x"}]}, {"lists": [{**ok, "from": 2000, "to": 1990}]}, {"lists": ["x"]}, {"series_top": 5}, {"lists": [{**ok, "kind": "x"}]}, {"lists": [{**ok, "id": "series-top"}]}):
            self.assertEqual(self.ask("/settings", {"top": 250, "series_top": 250, "lists": [], **bad})[0], 400, bad)
        self.assertEqual(self.ask("/settings", {})[0], 400)
        self.assertEqual(n("top"), 600)
        self.ask("/settings", {"top": 250, "series_top": 250, "lists": []})
        self.assertEqual(self.ask("/list/top-2.json")[0], 404)

    def test_order(self):
        o = {"top": 250, "series_top": 250, "lists": [{"name": "My first", "count": 5}]}
        self.assertEqual(self.ask("/settings", o)[1]["order"], [])
        o["lists"][0]["id"] = "my-first"
        self.assertEqual(self.ask("/settings", {**o, "order": ["upcoming", "my-first", "missing", "top", "top"]})[1]["order"], ["upcoming", "my-first", "top"])
        self.assertEqual(self.ask("/titles.json")[1]["settings"]["order"], ["upcoming", "my-first", "top"])
        self.assertEqual(self.ask("/settings", {**o, "lists": [], "order": ["my-first", "afi"]})[1]["order"], ["afi"])
        for bad in (None, "top", [1], ["a"] * 101):
            self.assertEqual(self.ask("/settings", {**o, "order": bad})[0], 400)

    def test_bad_requests(self):
        for d, content_type in (({"add": ["tt1"]}, "text/plain"), ({"add": "tt1"}, "application/json"), ([], "application/json"), ({"add": [1]}, "application/json")):
            self.assertEqual(self.ask("/my-list", d, content_type)[0], 400)
        self.assertEqual(self.ask(self.my_list + "my-list.json")[1], [])

    def test_title(self):
        self.assertEqual(self.ask("/title?id=tt0000001&kind=film")[1]["pending"], True)
        self.assertEqual(self.ask("/scores?film=tt0000001,tt0000002&series=tt0000003")[:2], (200, {}))
        self.assertEqual(self.ask("/people?id=nm0000158")[0], 200)
        for q in ("", "?film=", "?film=1", "?film=tt0000001'", "?film=" + ",".join("tt%07d" % i for i in range(101))):
            self.assertEqual(self.ask("/scores" + q)[0], 400)
        for bad in ("", "?id=tt1&kind=film", "?id=tt0000001", "?id=tt0000001&kind=x", "?id=../x&kind=film"):
            self.assertEqual(self.ask("/title" + bad)[0], 400, bad)
        self.assertEqual(web.numbers(self.folder), {})
        self.cookie = None
        self.assertEqual(self.ask("/title?id=tt0000001&kind=film")[0], 401)
        self.assertEqual(self.ask("/scores?film=tt0000001")[0], 401)

    def test_theme(self):
        self.assertEqual(self.ask("/session")[1]["user"]["theme"], "cinema")
        self.assertEqual(self.ask("/theme", {"theme": "classic"})[0], 200)
        self.assertEqual(self.ask("/session")[1]["user"]["theme"], "classic")
        self.assertEqual(self.ask("/theme", {"theme": "x"})[0], 400)


class Version(unittest.TestCase):
    def test_same_everywhere(self):
        here = os.path.dirname(os.path.abspath(__file__)); read = lambda *p: open(os.path.join(here, *p), encoding="utf-8").read()
        if os.path.exists(os.path.join(here, "CHANGELOG.md")):
            self.assertEqual(re.search(r'id="version">(.+?)<', read("web", "index.html"))[1], re.search(r"^## (v\S+)$", read("CHANGELOG.md"), re.M)[1])


class Languages(unittest.TestCase):
    def test_links_and_languages(self):
        v = lambda **k: {a: {"value": b} for a, b in k.items()}
        rows = [v(i="tt1", rt="m/a_long", lang="American English"), v(i="tt1", rt="m/a", lang="German"), v(i="tt1", rt="m/a", lang="English"), v(i="tt2", mc="movie/b", lang="no linguistic content")]
        known, asked = {"tt1": {"mc": "movie/a"}, "tt3": {"lang": ["French"]}, "tt4": {"lang": [], "rt": "m/d"}}, []
        with mock.patch.object(refresh, "wikidata", lambda q: asked.append(q) or rows), mock.patch.object(refresh.time, "sleep"):
            refresh.links(["tt1", "tt2", "tt3", "tt4"], {"tt4"}, known)
        self.assertEqual(known, {"tt1": {"mc": "movie/a", "rt": "m/a", "lang": ["English", "German"]}, "tt2": {"mc": "movie/b", "lang": []}, "tt3": {"lang": ["French"]}, "tt4": {"lang": [], "rt": "m/d"}})
        self.assertNotIn("tt3", asked[0]); self.assertIn("tt4", asked[0])
        self.assertEqual([refresh.language(n) for n in ("Brazilian Portuguese", "French Sign Language", "Mandarin", "Persian language")], ["Portuguese", "French Sign Language", "Mandarin", "Persian"])

if __name__ == "__main__":
    unittest.main()
