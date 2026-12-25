import functools, json, os, tempfile, threading, time, unittest, urllib.error, urllib.request
import users, web

L = "test-password"


class Test(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory(); self.addCleanup(t.cleanup); self.folder = t.name
        users.COST = (2, 1, 1); users.attempts.clear()
        f = lambda i: {"id": i, "title": i, "year": 2000}
        with open(os.path.join(t.name, "titles.json"), "w", encoding="utf-8") as d:
            json.dump({"refreshed": "x", "errors": [], "film": {"ranked": [f("tt1"), f("tt2")]}, "series": {"ranked": []}}, d)
        self.s = web.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(web.Page, folder=t.name))
        threading.Thread(target=self.s.serve_forever, kwargs={"poll_interval": .02}, daemon=True).start()
        self.addCleanup(self.s.server_close); self.addCleanup(self.s.shutdown)

    def ask(self, path, d=None, who=None, **z):
        """who: {'c': cookie}; signing in fills it."""
        who = {} if who is None else who
        r = urllib.request.Request("http://127.0.0.1:%d%s" % (self.s.server_port, path), None if d is None else json.dumps(d).encode(), {"Content-Type": "application/json", "Cookie": who.get("c", ""), **z})
        try:
            with urllib.request.urlopen(r, timeout=5) as o:
                if c := o.headers.get("Set-Cookie"):
                    who.update(c=c.split(";")[0], full=c)
                return o.status, json.load(o)
        except urllib.error.HTTPError as e:
            with e:
                return e.code, json.load(e)

    def two_users(self):
        a, b = {}, {}
        self.ask("/setup", {"name": "Ana", "password": L}, a)
        self.id = self.ask("/users", {"action": "add", "name": "Ivo", "password": L}, a)[1][1]["id"]
        self.ask("/login", {"name": "ivo", "password": L}, b)
        return a, b

    def test_signed_out(self):
        self.assertEqual(self.ask("/session")[1], {"setup": True, "user": None})
        self.two_users()
        self.assertEqual(self.ask("/session")[1], {"setup": False, "user": None})
        for path in ("/titles.json", "/library", "/programs", "/users"):
            self.assertEqual(self.ask(path)[0], 401, path)
        for path in web.COMMANDS - {"/setup", "/login"}:
            self.assertEqual(self.ask(path, {"x": 1})[0], 401, path)
        self.assertEqual(self.ask("/titles.json", who={"c": "catalogarr=wrong"})[0], 401)
        self.assertEqual(self.ask("/list/top.json")[0], 200)
        for path in ("/list/my-list.json", "/list/series-my-list.json", "/list/%s/my-list.json" % ("0" * 32)):
            self.assertEqual(self.ask(path)[0], 404, path)
        self.assertEqual(self.ask("/setup", {"name": "Intruder", "password": L})[0], 422)
        self.assertEqual(len(users.load_all(self.folder)), 2)

    def test_own_lists(self):
        a, b = self.two_users()
        self.ask("/my-list", {"add": ["tt2"]}, a)
        self.ask("/my-list", {"add": ["tt1"]}, b)
        self.assertEqual([[f["id"] for f in self.ask("/titles.json", who=x)[1]["mine"]] for x in (a, b)], [["tt2"], ["tt1"]])
        k = [self.ask("/session", who=x)[1]["user"]["listKey"] for x in (a, b)]
        self.assertEqual([self.ask("/list/%s/my-list.json" % x)[1][0]["imdb_id"] for x in k], ["tt2", "tt1"])

    def test_rights(self):
        a, b = self.two_users()
        for path in web.ADMIN_ONLY:
            self.assertEqual(self.ask(path, {"action": "remove", "id": "x"}, b)[0], 403, path)
        for path in ("/programs", "/users"):
            self.assertEqual(self.ask(path, who=b)[0], 403, path)
        self.assertEqual(self.ask("/add", {"id": "tt1"}, b)[0], 403)
        self.ask("/users", {"action": "rights", "id": self.id, "canAdd": True}, a)
        self.assertEqual(self.ask("/add", {"id": "tt1"}, b)[0], 422)  # allowed, but Radarr is not connected
        d = json.dumps(self.ask("/users", who=a)[1])
        for k in users.load_all(self.folder):
            self.assertNotIn(k["list_key"], d); self.assertNotIn(k["password"][1], d)
        self.assertNotIn(L, json.dumps(users.load_all(self.folder)))
        admin = users.load_all(self.folder)[0]["id"]
        for d in ({"action": "remove", "id": admin}, {"action": "x", "id": self.id}, {"action": "rights", "id": self.id, "canAdd": 1}, {"action": "remove"}, []):
            self.assertEqual(self.ask("/users", d, a)[0], 400, d)

    def test_sign_in(self):
        a, b = self.two_users()
        self.assertIn("HttpOnly; SameSite=Lax", a["full"]); self.assertNotIn("Secure", a["full"])
        c = {}; self.ask("/login", {"name": "Ana", "password": L}, c, **{"X-Forwarded-Proto": "https"}); self.assertIn("; Secure", c["full"])
        self.ask("/logout", {"x": 1}, dict(c)); self.assertEqual(self.ask("/titles.json", who=c)[0], 401)
        self.assertEqual(self.ask("/titles.json", who=a)[0], 200)
        self.assertEqual(self.ask("/login", {"name": "Ana", "password": 5})[0], 400)
        r = [self.ask("/login", {"name": n, "password": "wrong"})[1]["error"] for n in ("Ivo", "missing")]
        self.assertEqual(r[0], r[1])
        for _ in range(4):
            self.ask("/login", {"name": "IVO", "password": "wrong"})
        self.assertIn("Too many", self.ask("/login", {"name": "ivo", "password": L})[1]["error"])
        self.assertEqual(self.ask("/login", {"name": "Ana", "password": L})[0], 200)
        s = users.load(self.folder, "sessions.json", {}); users.save(self.folder, "sessions.json", {o: [v[0], time.time() - 1] for o, v in s.items()})
        self.assertEqual(self.ask("/titles.json", who=a)[0], 401)

    def test_passwords(self):
        a, b = self.two_users(); b2 = {}; self.ask("/login", {"name": "Ivo", "password": L}, b2)
        self.assertEqual(self.ask("/password", {"old": "wrong", "new": "new-password-1"}, b)[0], 422)
        self.assertEqual(self.ask("/password", {"old": L, "new": "short"}, b)[0], 422)
        self.assertEqual(self.ask("/password", {"old": L, "new": "new-password-1"}, b)[0], 200)
        self.assertEqual([self.ask("/titles.json", who=x)[0] for x in (a, b, b2)], [200, 200, 401])
        self.ask("/users", {"action": "password", "id": self.id, "password": "new-password-2"}, a)
        self.assertEqual(self.ask("/titles.json", who=b)[0], 401)
        self.assertEqual(self.ask("/login", {"name": "Ivo", "password": "new-password-2"}, b)[0], 200)
        for d in ({"name": "ANA", "password": L}, {"name": "a b", "password": L}, {"name": "x", "password": L}, {"name": "Eva", "password": "short"}):
            self.assertEqual(self.ask("/users", {"action": "add", **d}, a)[0], 422, d)
        self.ask("/my-list", {"add": ["tt1"]}, b)
        self.assertEqual(len(self.ask("/users", {"action": "remove", "id": self.id}, a)[1]), 1)
        self.assertEqual(self.ask("/titles.json", who=b)[0], 401)
        self.assertFalse(os.path.exists(os.path.join(self.folder, "my-list-%s.json" % self.id)))


if __name__ == "__main__":
    unittest.main()
