import functools, json, os, tempfile, threading, time, unittest, urllib.error, urllib.parse, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest import mock
import programs, users, web

KEY = "testkey"


class Fake(BaseHTTPRequestHandler):
    """Radarr or Sonarr in memory."""
    def reply(self, d, code=200):
        b = d if isinstance(d, bytes) else json.dumps(d).encode()
        self.send_response(code)
        if code == 302:
            self.send_header("Location", self.server.redirect_to)
        self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)

    def do_GET(self):
        s = self.server; u = urllib.parse.urlsplit(self.path); q = dict(urllib.parse.parse_qsl(u.query)); path = u.path.replace("/api/v3/", "")
        s.keys.append(self.headers.get("X-Api-Key"))
        if s.redirect_to:
            return self.reply({}, 302)
        if s.html:
            return self.reply(b"<html>")
        if self.headers.get("X-Api-Key") != KEY:
            return self.reply({}, 401)
        if path == "movie/lookup/imdb":
            return self.reply(next((m for m in s.items if m.get("imdbId") == q["imdbId"]), {"title": "F", "tmdbId": 7, "imdbId": q["imdbId"], "path": "/wrong"}) if q["imdbId"] != "tt2" else {"message": "x"}, 200 if q["imdbId"] != "tt2" else 404)
        if path == "series/lookup":
            return self.reply([{"title": "wrong", "tvdbId": 1}, {"title": "S", "tvdbId": 55, "imdbId": "tt5"}])
        if path == "release":
            s.queries.append(q); s.on.append([i["name"] for i in s.indexers if i["enableInteractiveSearch"]]); s.asked.append(q.get("movieId")); return self.reply(s.releases)
        if path == "episode":
            return self.reply(s.episodes)
        if path == "series/9":
            return self.reply({"id": 9})
        self.reply({"indexer": s.indexers, "system/status": {"appName": s.name, "version": "9"}, "qualityprofile": [{"id": 1, "name": "HD"}, {"id": 4, "name": "4K"}], "rootfolder": s.folders, "tag": s.tags, "movie": s.items, "series": s.items}[path])

    def do_POST(self):
        d = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.server.refuse:
            return self.reply([{"errorMessage": "No space"}], 400)
        if self.path.endswith("/tag"):
            self.server.tags.append({**d, "id": 20 + len(self.server.tags)}); return self.reply(self.server.tags[-1], 201)
        if self.path.endswith("/release"):
            self.server.grabbed.append(d); return self.reply({"message": "gone"}, 500) if d["guid"] == "broken" else self.reply({})
        self.server.added.append(d); d = {**d, "isAvailable": self.server.out}; self.reply({**d, "id": 9}, 201)

    def do_PUT(self):
        d = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        for i in self.server.indexers:
            if i["id"] in d["ids"]:
                i["enableInteractiveSearch"] = d["enableInteractiveSearch"]
        self.reply([], 202)

    def log_message(self, *a):
        pass


class Lists(Fake):
    """The same with import lists; it reads the address of a new list, like the real one."""
    def reply_error(self, text):
        self.reply([{"errorMessage": text}], 400)

    def do_GET(self):
        s, path = self.server, self.path.replace("/api/v3/", "")
        if self.headers.get("X-Api-Key") != KEY or not path.startswith(("importlist", "config")):
            return super().do_GET()
        radarr = s.name == "Radarr"
        schema = {"implementation": "StevenLuImport" if radarr else "CustomImport", "configContract": "c", "fields": [{"name": "link" if radarr else "baseUrl", "value": "x"}, {"name": "other", "value": 1}], "presets": [], "name": "", "tags": []}
        self.reply({"importlist": s.lists, "importlist/schema": [{"implementation": "Other", "fields": []}, schema], "config/importlist": {"listSyncLevel": s.level}}[path])

    def body(self):
        return json.loads(self.rfile.read(int(self.headers["Content-Length"])))

    def keep(self, d, i):
        url = d["fields"][0]["value"]
        try:
            with urllib.request.urlopen(url, timeout=5) as o:
                assert json.load(o)
        except (OSError, AssertionError):
            return self.reply_error("Unable to connect to import list")
        self.server.lists = [x for x in self.server.lists if x["id"] != i] + [{**d, "id": i}]
        self.reply({**d, "id": i}, 201)

    def do_POST(self):
        if self.path.endswith("/importlist"):
            return self.keep(self.body(), max(x["id"] for x in self.server.lists) + 1)
        if self.path.endswith("/command"):
            self.server.commands.append(self.body()); return self.reply({}, 201)
        super().do_POST()

    def do_PUT(self):
        self.keep(self.body(), int(self.path.split("/")[-1]))

    def do_DELETE(self):
        self.server.lists = [x for x in self.server.lists if x["id"] != int(self.path.split("/")[-1])]; self.reply(b"", 204)  # newer versions send no content


class Test(unittest.TestCase):
    def serve(self, h, **k):
        s = ThreadingHTTPServer(("127.0.0.1", 0), h); s.__dict__.update(k)
        threading.Thread(target=s.serve_forever, kwargs={"poll_interval": .02}, daemon=True).start()
        self.addCleanup(s.server_close); self.addCleanup(s.shutdown)
        s.url = "http://127.0.0.1:%d" % s.server_port
        return s

    def fake(self, name, items=()):
        return self.serve(Fake, name=name, items=list(items), tags=[{"id": 3, "label": "ana"}], added=[], keys=[], asked=[], releases=[], grabbed=[], on=[], queries=[], episodes=[], out=True, indexers=[{"id": i, "name": n, "protocol": t, "enableRss": r, "enableInteractiveSearch": m} for i, n, t, r, m in ((1, "News", "usenet", True, True), (2, "Torrents", "torrent", True, False), (3, "Off", "torrent", False, False))], redirect_to="", html=False, refuse=False, folders=[{"path": "/a"}, {"path": "/b"}])

    def setUp(self):
        t = tempfile.TemporaryDirectory(); self.addCleanup(t.cleanup); self.folder = t.name
        f = lambda i, **k: {"id": i, "title": i, "year": 2000, **k}
        with open(os.path.join(t.name, "titles.json"), "w", encoding="utf-8") as d:
            json.dump({"refreshed": "x", "errors": [], "film": {"ranked": [f("tt1"), f("tt2"), f("tt3")]}, "series": {"ranked": [f("tt5", tvdb="55"), f("tt6", tvdb=66)]}}, d)
        self.r = self.fake("Radarr", [{"id": 1, "imdbId": "tt3", "tmdbId": 3, "hasFile": True}, {"id": 2, "imdbId": "tt4", "tmdbId": 4, "hasFile": False}, {"id": 3, "tmdbId": 5}])
        self.s = self.fake("Sonarr", [{"id": 1, "tvdbId": 66, "statistics": {"episodeFileCount": 3, "percentOfEpisodes": 40.0}}, {"id": 2, "tvdbId": 77, "imdbId": "tt7", "statistics": {"episodeFileCount": 3, "percentOfEpisodes": 100.0}}, {"id": 3, "tvdbId": 88}])
        self.w = self.serve(functools.partial(web.Page, folder=t.name))
        users.COST = (2, 1, 1); users.attempts.clear()
        self.cookie = None; self.ask("/setup", {"name": "first", "password": "test-password"})

    def ask(self, path, d=None, content_type="application/json"):
        r = urllib.request.Request(self.w.url + path, None if d is None else json.dumps(d).encode(), {"Content-Type": content_type, "Cookie": self.cookie or ""})
        try:
            with urllib.request.urlopen(r, timeout=5) as o:
                self.cookie = (o.headers.get("Set-Cookie") or "").split(";")[0] or self.cookie
                return o.status, json.load(o)
        except urllib.error.HTTPError as e:
            with e:
                return e.code, json.load(e)

    def link(self, s, **k):
        return self.ask("/programs", {"program": s.name.lower(), "url": s.url + "/", "key": KEY, **k})

    def test_connection(self):
        self.assertEqual(self.ask("/programs"), (200, {"radarr": {}, "sonarr": {}}))
        self.assertEqual(self.ask("/library"), (200, {}))
        code, d = self.link(self.r, profile=4, folder="/b", search=False)
        self.assertEqual((code, d), (200, {"url": self.r.url, "profile": 4, "folder": "/b", "search": False, "indexers": [], "allIndexers": [{"name": "News", "usenet": True}, {"name": "Torrents", "usenet": False}], "version": "9", "profiles": [{"id": 1, "name": "HD"}, {"id": 4, "name": "4K"}], "folders": ["/a", "/b"]}))
        self.assertEqual(self.link(self.s, profile=99, folder="/missing")[1]["profile"], 1)
        self.assertEqual(self.ask("/programs", {"program": "radarr", "url": self.r.url, "key": "", "profile": 1})[1]["profile"], 1)  # same url, saved key
        for path in ("/programs", "/library", "/titles.json"):
            self.assertNotIn(KEY, json.dumps(self.ask(path)))
        self.assertEqual(self.ask("/programs", {"program": "radarr", "url": ""}), (200, {}))
        self.assertEqual(list(programs.load(self.folder)), ["sonarr"])
        if os.name == "posix":
            self.assertEqual(os.stat(os.path.join(self.folder, "programs.json")).st_mode & 0o777, 0o600)

    def test_key_does_not_leak(self):
        self.link(self.r)
        other = self.fake("Radarr")
        self.assertEqual(self.ask("/programs", {"program": "radarr", "url": other.url, "key": ""})[0], 422)
        self.assertEqual(other.keys, [])
        this_one = self.fake("Radarr"); this_one.redirect_to = other.url + "/api/v3/system/status"
        self.assertIn("redirects", self.link(this_one)[1]["error"])
        self.assertEqual(other.keys, [])
        self.assertEqual(programs.load(self.folder)["radarr"]["url"], self.r.url)

    def test_errors(self):
        self.assertIn("API key", self.link(self.r, key="wrong")[1]["error"])
        self.assertIn("There is no Radarr", self.ask("/programs", {"program": "radarr", "url": self.s.url, "key": KEY})[1]["error"])
        self.r.html = True; self.assertIn("not found", self.link(self.r)[1]["error"]); self.r.html = False
        self.r.folders = []; self.assertIn("root folder", self.link(self.r)[1]["error"])
        for url in ("ftp://x", "http://", "http://a:b@c", "http://x?y=1", "http://x:abc", "http://ž"):
            self.assertEqual(self.link(self.r, url=url)[0], 422, url)
        self.assertIn("did not respond", self.link(self.r, url="http://127.0.0.1:1")[1]["error"])
        for d in ({"program": "x", "url": "a"}, {"program": "radarr"}, {"program": "radarr", "url": 5}, []):
            self.assertEqual(self.ask("/programs", d)[0], 400, d)
        self.assertEqual(self.ask("/programs", {"program": "radarr", "url": ""}, "text/plain")[0], 400)
        self.assertEqual(programs.load(self.folder), {})

    def test_library(self):
        self.link(self.r); self.link(self.s)
        self.assertEqual(self.ask("/library")[1], {"radarr": {"titles": {"tt3": "have", "tt4": "added"}}, "sonarr": {"titles": {"66": "partial", "77": "have", "tt7": "have", "88": "added"}}})
        self.r.shutdown(); self.r.server_close(); programs.cached.clear()
        d = self.ask("/library")[1]
        self.assertIn("did not respond", d["radarr"]["error"]); self.assertEqual(len(d["sonarr"]["titles"]), 4)

    def test_adding(self):
        self.assertIn("not connected", self.ask("/add", {"id": "tt1"})[1]["error"])
        self.link(self.r, profile=4, folder="/b", search=False); self.link(self.s)
        self.ask("/library")
        self.assertEqual(self.ask("/add", {"id": "tt1"}), (200, {"state": "added"}))
        self.assertEqual(self.r.added, [{"title": "F", "tmdbId": 7, "imdbId": "tt1", "qualityProfileId": 4, "rootFolderPath": "/b", "monitored": True, "tags": [21], "minimumAvailability": "released", "addOptions": {"searchForMovie": False}}])
        self.assertEqual(self.ask("/library")[1]["radarr"]["titles"]["tt1"], "added")
        self.assertEqual(self.ask("/add", {"id": "tt5"})[1], {"state": "added"})
        self.assertEqual({k: self.s.added[0][k] for k in ("tvdbId", "rootFolderPath", "addOptions")}, {"tvdbId": 55, "rootFolderPath": "/a", "addOptions": {"monitor": "all", "searchForMissingEpisodes": True}})
        self.assertEqual(self.ask("/add", {"id": "tt3"})[1], {"state": "have"})  # already in Radarr
        self.assertEqual(len(self.r.added), 1)
        self.assertIn("could not find", self.ask("/add", {"id": "tt2"})[1]["error"])
        self.assertIn("could not find", self.ask("/add", {"id": "tt6"})[1]["error"])
        self.assertEqual(self.ask("/add", {"id": "tt999"})[0], 400)
        self.r.refuse = True; self.assertIn("No space", self.ask("/add", {"id": "tt1"})[1]["error"])

    def test_chosen_indexers(self):
        def added(i="tt1"):
            self.r.grabbed.clear(); self.r.added.clear(); self.ask("/add", {"id": i})
            for _ in range(200):
                if "searching" not in (d := self.ask("/found?id=" + i)[1]):
                    return d.get("text"), [g["guid"] for g in self.r.grabbed]
                pause(.02)
        pause = time.sleep; quick = mock.patch.object(programs.time, "sleep", lambda s: pause(.01)); quick.start(); self.addCleanup(quick.stop); programs.outcomes.clear()
        r = lambda guid, indexer, weight, **k: {"guid": guid, "indexerId": 5, "indexer": indexer, "releaseWeight": weight, "rejected": False, **k}
        self.r.releases = [r("t", "Torrents", 0), r("bad", "News", 1, rejected=True), r("second", "News", 3), r("best", "News", 2)]
        self.link(self.r)
        self.assertEqual(self.ask("/add", {"id": "tt1"})[0], 200); self.assertEqual(self.ask("/found?id=tt1")[1], {})
        self.assertTrue(self.r.added[0]["addOptions"]["searchForMovie"])  # all indexers: Radarr searches by itself
        self.assertEqual(self.link(self.r, indexers=["News", "Unknown", 5])[1]["indexers"], ["News"])
        self.assertEqual(self.link(self.r)[1]["indexers"], ["News"])  # not sent, so not changed
        self.assertEqual(added(), ("F is downloading from News", ["best"])); self.assertFalse(self.r.added[0]["addOptions"]["searchForMovie"])
        self.r.releases[3]["guid"] = "broken"; self.assertEqual(added(), ("F is downloading from News", ["broken", "second"]))
        self.r.releases = self.r.releases[:2]; text, grabbed = added(); self.assertIn("nothing suitable on News", text); self.assertEqual(grabbed, [])
        # an indexer without Interactive Search has it only during the search
        self.assertEqual(self.r.on[-1], ["News"]); self.link(self.r, indexers=["Torrents"]); self.assertEqual(added(), ("F is downloading from Torrents", ["t"]))
        self.assertEqual(self.r.on[-1], ["News", "Torrents"]); self.assertFalse(self.r.indexers[1]["enableInteractiveSearch"]); self.assertEqual(programs.borrowed, {})
        p = programs.load(self.folder)["radarr"]
        with programs.interactive(self.folder, "radarr", p):
            with programs.interactive(self.folder, "radarr", p):
                pass
            self.assertTrue(self.r.indexers[1]["enableInteractiveSearch"])  # another search still needs it
        self.assertFalse(self.r.indexers[1]["enableInteractiveSearch"])
        self.r.releases = {"x": 1}; self.assertIn("did not work", added()[0])
        asked = len(self.r.asked); self.r.out = False; self.assertIn("not released yet", added()[0]); self.assertEqual(len(self.r.asked), asked)
        self.link(self.r, indexers=["News"], search=False); programs.outcomes.clear(); self.assertEqual(added(), (None, [])); self.assertFalse(self.r.added[0]["addOptions"]["searchForMovie"])
        self.assertEqual(self.link(self.r, indexers=[])[1]["indexers"], [])
        self.assertEqual(self.link(self.r, indexers="News")[0], 400)

    def test_chosen_indexers_series(self):
        pause = time.sleep; quick = mock.patch.object(programs.time, "sleep", lambda s: pause(.005)); quick.start(); self.addCleanup(quick.stop); programs.outcomes.clear()

        def added():
            self.s.grabbed.clear(); self.s.added.clear(); self.s.queries.clear(); self.ask("/add", {"id": "tt5"})
            for _ in range(300):
                if "searching" not in (d := self.ask("/found?id=tt5")[1]):
                    return d.get("text"), [g["guid"] for g in self.s.grabbed]
                pause(.02)
        e = lambda s, n, **k: {"id": s * 100 + n, "seasonNumber": s, "episodeNumber": n, "hasFile": False, "monitored": True, "airDateUtc": "2001-01-01T00:00:00Z", **k}
        r = lambda guid, w, season, eps, indexer="News", **k: {"guid": guid, "indexerId": 1, "indexer": indexer, "releaseWeight": w, "rejected": False, "mappedSeasonNumber": season, "mappedEpisodeNumbers": eps, **k}
        self.s.episodes = [e(0, 1), e(1, 1), e(1, 2), e(1, 3), e(2, 1), e(2, 2, airDateUtc="2999-01-01T00:00:00Z"), e(2, 3, airDateUtc=None)]
        self.s.releases = [r("torrent", 0, 1, [1, 2, 3], "Torrents"), r("bad", 1, 1, [1, 2, 3], rejected=True), r("e1", 2, 1, [1]), r("e1 again", 3, 1, [1]), r("pack", 4, 1, [1, 2, 3]), r("broken", 5, 1, [2]), r("e2", 6, 1, [2]), r("s2", 7, 2, [1])]
        self.link(self.s); self.assertEqual(self.link(self.s, indexers=["News", "Torrents"])[1]["indexers"], ["News", "Torrents"])
        self.assertEqual(added(), ("S: all 4 episodes are downloading from Torrents and News", ["torrent", "s2"]))
        self.assertFalse(self.s.added[0]["addOptions"]["searchForMissingEpisodes"])
        self.assertEqual(self.s.queries, [{"seriesId": "9", "seasonNumber": "1"}, {"episodeId": "201"}])
        self.assertFalse(self.s.indexers[1]["enableInteractiveSearch"])
        self.link(self.s, indexers=["News"])
        self.assertEqual(added(), ("S: 3 of 4 episodes are downloading from News", ["e1", "broken", "e2", "s2"]))
        self.s.releases = []; self.assertIn("nothing suitable on News", added()[0])
        self.s.releases = {"x": 1}; self.assertIn("did not work", added()[0])
        self.s.episodes = self.s.episodes[:1]; self.assertIn("no aired episodes", added()[0]); self.assertEqual(self.s.queries, [])

    def test_requests(self):
        self.link(self.r); self.link(self.s); admin = self.cookie; who = {}
        for n in ("Ana", "Žac.Đ"):
            self.cookie = admin; self.ask("/users", {"action": "add", "name": n, "password": "test-password"})
            self.ask("/login", {"name": n, "password": "test-password"}); who[n] = self.cookie

        def as_user(k, action=None, i=None):
            self.cookie = k
            return self.ask("/requests", {"action": action, "id": i} if action else None)
        a, z = who["Ana"], who["Žac.Đ"]
        self.assertEqual(self.ask("/add", {"id": "tt1"})[0], 403)
        self.assertEqual(as_user(a, "send", "tt1")[1][0]["state"], "waiting"); as_user(a, "send", "tt1"); as_user(z, "send", "tt1"); as_user(z, "send", "tt5")
        self.assertEqual([(x["title"]["id"], x["users"]) for x in as_user(admin)[1]], [("tt1", ["Ana", "Žac.Đ"]), ("tt5", ["Žac.Đ"])])
        self.assertEqual([x["title"]["id"] for x in as_user(a)[1]], ["tt1"]); self.assertNotIn("users", as_user(a)[1][0])
        for d in ("approve", "decline"):
            self.assertEqual(as_user(a, d, "tt1")[0], 403)
        self.assertEqual(self.r.added, [])
        self.r.refuse = True; self.assertEqual(as_user(admin, "approve", "tt1")[0], 422); self.assertEqual(len(as_user(admin)[1]), 2); self.r.refuse = False
        self.assertEqual(len(as_user(admin, "approve", "tt1")[1]), 1)
        self.assertEqual([o["label"] for o in self.r.tags], ["ana", "zac-d"]); self.assertEqual(self.r.added[0]["tags"], [3, 21])
        self.assertEqual(as_user(a)[1], []); self.assertEqual(as_user(admin, "approve", "tt1")[0], 422)
        as_user(admin, "decline", "tt5"); self.assertEqual(as_user(z)[1][0]["state"], "declined"); self.assertEqual(as_user(admin)[1], []); self.assertEqual(self.s.added, [])
        as_user(z, "send", "tt5"); self.cookie = admin; self.ask("/add", {"id": "tt5"})  # the administrator adds it, which closes the request
        self.assertEqual([o["label"] for o in self.s.tags], ["ana", "first", "zac-d"]); self.assertEqual(as_user(z)[1], [])
        as_user(a, "send", "tt2"); self.assertEqual(as_user(a, "cancel", "tt2")[1], []); as_user(a, "send", "tt2")
        for d in (("x", "tt1"), ("send", "tt999"), ("send", []), ("cancel", None)):
            self.assertEqual(as_user(a, *d)[0], 400, d)
        self.cookie = admin; self.ask("/users", {"action": "remove", "id": next(u["id"] for u in self.ask("/users")[1] if u["name"] == "Ana")})
        self.assertEqual(as_user(admin)[1], [])
        self.ask("/programs", {"program": "radarr", "url": ""}); self.assertIn("not connected", as_user(z, "send", "tt1")[1]["error"])

    def test_sync(self):
        theirs = {"id": 1, "name": "Theirs", "implementation": "StevenLu2Import", "fields": [{"name": "source", "value": 0}]}
        for s in (self.r, self.s):
            s.RequestHandlerClass = Lists; s.lists, s.level, s.commands = [theirs], "disabled", []
        on = {"action": "on", "list": "top", "address": self.w.url, "profile": 4, "folder": "/b", "search": False}
        self.assertEqual(self.ask("/sync")[1], {})
        self.assertIn("not connected", self.ask("/sync", on)[1]["error"])
        for n, s in (("radarr", self.r), ("sonarr", self.s)):
            self.ask("/programs", {"program": n, "url": s.url, "key": KEY})
        self.assertEqual(self.ask("/sync")[1], {"radarr": {"lists": {}}, "sonarr": {"lists": {}}})
        self.assertEqual(self.ask("/sync", on), (200, {"radarr": {"lists": {"/list/top.json": {"on": True}}}, "sonarr": {"lists": {}}}))
        x = self.r.lists[1]
        self.assertEqual({k: x[k] for k in ("name", "qualityProfileId", "rootFolderPath", "searchOnAdd", "enableAuto", "minimumAvailability", "tags")},
                         {"name": "CatalogARR: Top 250", "qualityProfileId": 4, "rootFolderPath": "/b", "searchOnAdd": False, "enableAuto": True, "minimumAvailability": "released", "tags": [21]})
        self.assertEqual(x["fields"], [{"name": "link", "value": self.w.url + "/list/top.json"}, {"name": "other", "value": 1}])
        self.assertEqual(self.r.commands, [{"name": "ImportListSync", "definitionId": x["id"]}])
        self.ask("/sync", {**on, "search": True})  # again: changed, not doubled
        self.assertEqual([(l["name"], l.get("searchOnAdd")) for l in self.r.lists], [("Theirs", None), ("CatalogARR: Top 250", True)])
        self.ask("/sync", {**on, "list": "series-top"})
        x = self.s.lists[1]
        self.assertEqual((x["fields"][0]["value"], x["shouldMonitor"], x["enableAutomaticAdd"], x["seasonFolder"], x["searchForMissingEpisodes"]), (self.w.url + "/list/series-top.json", "all", True, True, False))
        # a personal list has the secret key in its address
        self.assertIn("nothing on this list", self.ask("/sync", {**on, "list": "my-list"})[1]["error"])
        self.ask("/my-list", {"add": ["tt1"]}); key = self.ask("/session")[1]["user"]["listKey"]
        self.assertIn("/list/%s/my-list.json" % key, self.ask("/sync", {**on, "list": "my-list"})[1]["radarr"]["lists"])
        self.assertEqual(self.r.lists[-1]["name"], "CatalogARR: My list")
        for bad in ({"list": "missing"}, {"action": "x"}, {"address": 5}):
            self.assertEqual(self.ask("/sync", {**on, **bad})[0], 400, bad)
        for bad, text in (({"profile": 9}, "Choose"), ({"folder": "/x"}, "Choose"), ({"address": "http://127.0.0.1:1"}, "Unable to connect")):
            self.assertIn(text, self.ask("/sync", {**on, **bad})[1]["error"])
        # stopping leaves all other lists alone, and so does removing a list of ours in the settings
        self.assertEqual(list(self.ask("/sync", {"action": "off", "list": "top"})[1]["radarr"]["lists"]), ["/list/%s/my-list.json" % key])
        self.ask("/settings", {"top": 250, "series_top": 250, "lists": [{"name": "Old", "count": 5, "to": 2001}]}); self.ask("/sync", {**on, "list": "old"})
        self.assertEqual(len(self.r.lists), 3)
        self.assertEqual(self.ask("/settings", {"top": 250, "series_top": 250, "lists": []})[0], 200)
        self.assertEqual([l["name"] for l in self.r.lists], ["Theirs", "CatalogARR: My list"])
        # a program that cleans its library would lose everything that is on no list
        for level in ("removeAndDelete", "keepAndUnmonitor"):
            self.r.level = level
            self.assertIn("Clean Library Level", self.ask("/sync", on)[1]["error"]); self.assertEqual(len(self.r.lists), 2)
        # only the administrator
        self.ask("/users", {"action": "add", "name": "ana", "password": "test-password", "canAdd": True}); self.cookie = None
        self.ask("/login", {"name": "ana", "password": "test-password"})
        self.assertEqual((self.ask("/sync")[0], self.ask("/sync", on)[0]), (403, 403))


if __name__ == "__main__":
    unittest.main()
