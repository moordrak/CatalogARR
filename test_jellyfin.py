import base64, copy, json, re, tempfile, threading, time, unittest, urllib.parse
from unittest import mock
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import covers, jellyfin, programs, users, web

KEY = "abc123"


class Fake(BaseHTTPRequestHandler):
    """Jellyfin in memory. The id of a collection comes from its name, like in the real one, where it comes from the folder."""
    def reply(self, d=None, code=200):
        b = b"" if d is None else json.dumps(d).encode()
        self.send_response(204 if d is None and code == 200 else code); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)

    def handle_any(self):
        s, u = self.server, urllib.parse.urlsplit(self.path); q = dict(urllib.parse.parse_qsl(u.query)); m, p = self.command, u.path
        raw = self.rfile.read(int(self.headers.get("Content-Length") or 0)); body = json.loads(raw) if raw and self.headers["Content-Type"] == "application/json" else None
        if self.headers.get("Authorization") != 'MediaBrowser Token="%s"' % KEY:
            return self.reply({}, 401)
        if s.code:
            return self.reply({}, s.code)
        if m != "GET":
            s.writes.append((m, p, q.get("name") or q.get("ids")))
        if p == "/System/Info":
            return self.reply({"ProductName": s.product, "ServerName": "Home", "Version": "12.4.0"})
        if p == "/Users":
            return self.reply([{"Id": "u1", "Policy": {"IsAdministrator": False}}, {"Id": "u2", "Policy": {"IsAdministrator": True, "EnableAllFolders": True}}])
        if p == "/Items" and "parentId" in q:
            return self.reply({"Items": [x for x in s.items if x["Id"] in s.sets[q["parentId"]]["members"]] if q["userId"] == "u2" else []})
        if p == "/Items":
            if "ids" in q:
                return self.reply({"Items": [{**x, "ServerId": "sid"} for x in s.items if x["Id"] == q["ids"]]})
            return self.reply({"Items": [{k: v for k, v in c.items() if k != "members"} for c in s.sets.values()] if q["includeItemTypes"] == "BoxSet" else s.items})
        if p == "/Collections":
            i = "c-" + re.sub(r"\W", "_", q["name"])
            assert i not in s.sets, "two collections with the same folder"
            s.sets[i] = {"Id": i, "Name": q["name"], "Type": "BoxSet", "ProviderIds": {}, "Overview": "x", "members": []}
            return self.reply({"Id": i})
        if g := re.fullmatch(r"/Collections/(.+)/Items", p):
            l = q["ids"].split(","); c = s.sets[g[1]]; assert len(l) <= 100
            c["members"] = c["members"] + l if m == "POST" else [i for i in c["members"] if i not in l]
            return self.reply()
        if g := re.fullmatch(r"/Items/(.+)/Images/Primary", p):
            assert self.headers["Content-Type"] == "image/jpeg"; s.images[g[1]] = base64.b64decode(raw); return self.reply()
        i = p.split("/")[-1]
        if m == "GET":
            return self.reply({k: v for k, v in s.sets[i].items() if k != "members"})
        if m == "DELETE":
            del s.sets[i]  # an error here means that something other than a collection was to be deleted
        else:
            assert body["Overview"] == "x"; s.sets[i].update(ProviderIds=body["ProviderIds"], ForcedSortName=body["ForcedSortName"])
        self.reply()

    do_GET = do_POST = do_DELETE = handle_any

    def log_message(self, *a):
        pass


def movie(i, n, path="/films/"):
    return {"Id": i, "Type": "Movie", "Name": i, "Path": path + i, "ProviderIds": {"Imdb": "tt%d" % n}}


class Test(unittest.TestCase):
    def fake(self):
        s = ThreadingHTTPServer(("127.0.0.1", 0), Fake)
        s.__dict__.update(items=[movie("a", 1), movie("b", 2), movie("copy", 1, "/a/plugins/recs/"), {"Id": "s", "Type": "Series", "Path": "/s", "ProviderIds": {"Tvdb": "55"}}], sets={}, images={}, writes=[], code=0, product="Jellyfin Server")
        threading.Thread(target=s.serve_forever, kwargs={"poll_interval": .02}, daemon=True).start()
        self.addCleanup(s.server_close); self.addCleanup(s.shutdown)
        s.url = "http://127.0.0.1:%d" % s.server_port
        return s

    def setUp(self):
        t = tempfile.TemporaryDirectory(); self.addCleanup(t.cleanup); self.folder = t.name; jellyfin.wake.clear()
        self.draw = lambda folder, l: b"cover of " + l["id"].encode()
        for p in (mock.patch.object(covers, "cover", lambda *a: self.draw(*a)), mock.patch.object(covers, "Image", True)):
            p.start(); self.addCleanup(p.stop)
        f = lambda n, **k: {"id": "tt%d" % n, "title": str(n), "year": 2000, "genres": ["Horror"], **k}
        self.titles = {"refreshed": "x", "errors": [], "film": {"ranked": [f(1), f(2), f(3)], "popular": [f(2)], "upcoming": [f(9)]}, "series": {"ranked": [f(5, tvdb="55"), f(6)], "popular": []},
                       "critics": {"afi": [f(2), f(5, tvdb="55", kind="series")]}}
        web.save(self.folder, "titles.json", self.titles)
        self.one, self.two = self.fake(), self.fake()

    def do(self, action, **d):
        jellyfin.manage(self.folder, {"action": action, **d}, web.shared_lists(self.folder))

    def run_update(self):
        jellyfin.update_all(self.folder, web.shared_lists(self.folder, partial=False))
        return jellyfin.status(self.folder, [])["servers"]

    def content(self, s):
        return {c["Name"]: sorted(c["members"]) for c in s.sets.values()}

    EXPECTED = {"Top 250": ["a", "b"], "Popular": ["b"], "AFI": ["b", "s"], "Top 250 series": ["s"]}

    def test_both_servers(self):
        for s in (self.one, self.two):
            self.do("connect", url=s.url, key=KEY)
        r = self.run_update()
        self.assertEqual([(x["count"], x["error"], x["name"]) for x in r], [(4, "", "Home")] * 2); self.assertNotIn(KEY, json.dumps(r))
        for s in (self.one, self.two):
            self.assertEqual(self.content(s), self.EXPECTED); s.writes.clear()
        self.run_update(); self.assertEqual(self.one.writes + self.two.writes, [])  # nothing changed, nothing is written

    def test_changes(self):
        self.do("connect", url=self.one.url, key=KEY); self.run_update()
        self.one.items.append(movie("new", 3)); self.titles["film"]["popular"] = []; web.save(self.folder, "titles.json", self.titles)
        web.save(self.folder, "settings.json", {"top": 100, "series_top": 250, "order": [], "lists": [{"id": "h", "kind": "film", "name": "Horror", "count": 2, "genre": "Horror", "from": None, "to": None}]})
        self.run_update(); self.assertEqual(self.content(self.one), {"Top 100": ["a", "b", "new"], "Horror": ["a", "b"], "AFI": ["b", "s"], "Top 250": ["s"]})
        self.do("lists", off=["h", "afi", "nonsense"]); self.assertEqual(jellyfin.load(self.folder)["off"], ["h", "afi"]); self.run_update()
        self.assertEqual(sorted(self.content(self.one)), ["Top 100", "Top 250"])
        self.one.items.pop(1); self.one.sets["c-Top_100"]["members"].remove("b"); self.run_update(); self.assertEqual(self.content(self.one)["Top 100"], ["a", "new"])

    def test_order(self):
        order = lambda: [c["Name"] for c in sorted(self.one.sets.values(), key=lambda c: c.get("ForcedSortName", c["Name"]))]
        self.one.sets["c-mine"] = {"Id": "c-mine", "Name": "12 films", "Type": "BoxSet", "ProviderIds": {}, "members": []}
        self.do("connect", url=self.one.url, key=KEY); self.run_update()
        self.assertEqual(order(), ["Top 250", "Popular", "Top 250 series", "AFI", "12 films"])
        for c in self.one.sets.values():  # collections made before the sort title existed
            c.pop("ForcedSortName", None)
        self.one.writes.clear(); self.run_update(); self.assertEqual({w[0] for w in self.one.writes}, {"POST"}); self.assertEqual(order()[0], "Top 250")
        web.save(self.folder, "settings.json", {"order": ["popular", "top"], "lists": [{"id": "h", "kind": "film", "name": "Horror", "count": 2, "genre": "Horror", "from": None, "to": None}]})
        self.run_update(); self.assertEqual(order(), ["Popular", "Top 250", "Horror", "Top 250 series", "AFI", "12 films"]); self.assertNotIn("ForcedSortName", self.one.sets["c-mine"])

    def test_copied_database(self):
        """The second server gets a copy of the first one every night."""
        for s in (self.one, self.two):
            self.do("connect", url=s.url, key=KEY)
        self.run_update()
        self.two.sets = {"x" + i: {**copy.deepcopy(c), "Id": "x" + i} for i, c in self.one.sets.items()}; self.two.writes.clear()
        self.assertEqual([x["error"] for x in self.run_update()], ["", ""]); self.assertTrue(all("/Images/" in w[1] for w in self.two.writes)); self.assertEqual(self.content(self.two), self.EXPECTED)

    def test_other_collections_stay(self):
        mine = {"Id": "c-mine", "Name": "TOP 250", "Type": "BoxSet", "ProviderIds": {"Tmdb": "1"}, "members": ["a"]}; self.one.sets["c-mine"] = mine
        self.do("connect", url=self.one.url, key=KEY); self.run_update()
        self.assertEqual(set(self.content(self.one)), {"TOP 250", "Top 250 (CatalogARR)", "Popular", "AFI", "Top 250 (CatalogARR) series"})
        self.do("lists", off=[l["id"] for l in web.shared_lists(self.folder)]); self.run_update(); self.assertEqual(self.one.sets, {"c-mine": mine})

    def test_lost_mark(self):
        self.do("connect", url=self.one.url, key=KEY); self.run_update()
        for c in self.one.sets.values():
            c["ProviderIds"] = {}
        self.run_update(); self.assertEqual(self.content(self.one), self.EXPECTED); self.assertTrue(all(c["ProviderIds"] for c in self.one.sets.values()))

    def test_empty_library_and_errors(self):
        for s in (self.one, self.two):
            self.do("connect", url=s.url, key=KEY)
        self.run_update(); self.one.items = []; self.two.code = 503
        r = self.run_update(); self.assertIn("empty", r[0]["error"]); self.assertIn("starting", r[1]["error"]); self.assertEqual(r[0]["count"], 4)
        self.assertEqual(len(self.one.sets), 4)
        self.do("remove", id=r[0]["id"]); self.assertEqual(len(jellyfin.status(self.folder, [])["servers"]), 1); self.assertEqual(len(self.one.sets), 4)

    def test_partial_lists_wait(self):
        web.save(self.folder, "titles.json", {**self.titles, "partial": True})
        self.assertIsNone(web.shared_lists(self.folder, partial=False)); self.assertTrue(web.shared_lists(self.folder))

    def test_covers(self):
        for s in (self.one, self.two):
            self.do("connect", url=s.url, key=KEY)
        self.do("covers", on=False); self.run_update(); self.assertEqual(self.one.images, {})
        self.do("covers", on=True); self.run_update()
        for s in (self.one, self.two):
            self.assertEqual({s.sets[i]["Name"]: b for i, b in s.images.items()}, {"Top 250": b"cover of top", "Popular": b"cover of popular", "AFI": b"cover of afi", "Top 250 series": b"cover of series-top"}); s.images.clear()
        self.titles["film"]["popular"].append(self.titles["film"]["ranked"][0]); web.save(self.folder, "titles.json", self.titles)
        self.run_update(); self.assertEqual(self.one.images, {"c-Popular": b"cover of popular"})  # only the changed one
        self.do("lists", off=["afi"]); self.run_update(); self.do("lists", off=[]); self.one.images.clear(); self.run_update()
        self.assertEqual(list(self.one.images), ["c-AFI"])  # made again, so it needs its cover again

    def test_posters_unavailable(self):
        def fail(*a):
            raise covers.Unavailable("code 503")
        self.draw = fail; self.do("connect", url=self.one.url, key=KEY); r = self.run_update()[0]
        self.assertIn("covers", r["error"]); self.assertEqual(r["count"], 4); self.assertEqual(self.content(self.one), self.EXPECTED)
        self.draw = lambda *a: b"x"; self.assertEqual(self.run_update()[0]["error"], ""); self.assertEqual(len(self.one.images), 4)

    def test_play(self):
        for s in (self.one, self.two):
            self.do("connect", url=s.url, key=KEY)
        everything = web.known_titles(self.folder); self.assertEqual(jellyfin.playable(self.folder, everything)["ids"], []); self.run_update()
        p = jellyfin.playable(self.folder, everything); self.assertEqual((p["name"], p["logo"], sorted(p["ids"])), ("Home", "play.svg", ["tt1", "tt2", "tt5"]))
        go = lambda i: jellyfin.play_address(self.folder, everything[i])
        self.assertEqual(go("tt1"), self.one.url + "/web/#/details?id=a&serverId=sid"); self.assertEqual(go("tt5"), self.one.url + "/web/#/details?id=s&serverId=sid")
        self.one.code = 503; self.assertEqual(go("tt1"), self.two.url + "/web/#/details?id=a&serverId=sid")  # the first one does not work
        self.one.code = 0; self.one.items = []; self.assertTrue(go("tt1").startswith(self.two.url))  # removed since the last update
        self.do("play", name=" Cinema ", url="https://films.example.com/"); self.assertTrue(go("tt1").startswith("https://films.example.com/web/#/"))
        self.assertEqual(jellyfin.playable(self.folder, everything)["name"], "Cinema")
        self.two.code = 503; self.assertRaises(programs.UserError, go, "tt1"); self.assertRaises(programs.UserError, go, "tt3")

    def test_play_settings(self):
        png = b"\x89PNG\r\n\x1a\n1234"
        self.do("play", name="", url="", logo=base64.b64encode(png).decode()); self.assertTrue(jellyfin.playable(self.folder, {})["logo"].startswith("play-logo?"))
        for d in (dict(name="x", url="javascript:alert(1)"), dict(name="x", url="", logo=base64.b64encode(b"<svg onload=1>").decode())):
            with self.assertRaises(programs.UserError):
                self.do("play", **d)
        with self.assertRaises(ValueError):
            self.do("play", name="x" * 31, url="")

    def test_worker(self):
        """After a change the page is told about work in progress until the result is there."""
        slow = lambda: time.sleep(.3) or web.shared_lists(self.folder, partial=False)
        threading.Thread(target=jellyfin.worker, args=(self.folder, slow, lambda: web.changed(self.folder)), daemon=True).start()
        for off, count in (([], 4), (["afi"], 3)):
            self.do("connect", url=self.one.url, key=KEY) if not off else self.do("lists", off=off)
            end = time.monotonic() + 10
            while (r := jellyfin.status(self.folder, []))["working"] and time.monotonic() < end:
                time.sleep(.02)
            self.assertEqual(r["servers"][0]["count"], count)
        self.do("remove", id=r["servers"][0]["id"])

    def test_connect(self):
        for text, d in (("API key", dict(url=self.one.url, key="wrong")), ("Enter the API key", dict(url=self.one.url, key="")), ("not valid", dict(url="file:///x", key=KEY)), ("not valid", dict(url=self.one.url, key='a"b')), ("did not respond", dict(url="127.0.0.1:1", key=KEY))):
            self.assertIn(text, self.error(**d))
        self.one.product = "Emby"; self.assertIn("no Jellyfin", self.error(url=self.one.url, key=KEY)); self.one.product = "Jellyfin Server"
        self.do("connect", url=self.one.url, key=KEY); self.assertIn("already", self.error(url=self.one.url, key=KEY))
        i = jellyfin.load(self.folder)["servers"][0]["id"]; self.do("connect", id=i, url=self.one.url, key="")
        self.assertIn("Enter the API key", self.error(id=i, url=self.two.url, key=""))  # a saved key never goes to another address

    def error(self, **d):
        with self.assertRaises(programs.UserError) as e:
            self.do("connect", **d)
        return str(e.exception)
