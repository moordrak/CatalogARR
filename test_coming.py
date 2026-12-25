import json, os, tempfile, unittest, urllib.parse
from unittest import mock
import coming, jellyfin, programs, users

JPEG, KEY = b"\xff\xd8 poster", {"id": "s1", "name": "Home", "version": "1", "url": "http://jf", "key": "k"}


def film(i, **d):
    return {"id": i, "title": "Film " + i, "year": 2027, "description": "A < B & C", "released": "2027-03-05", **d}


class Fake:
    """The part of Jellyfin that holds libraries."""
    def __init__(self):
        self.libraries, self.writes, self.sees = [{"Name": "Movies", "Locations": ["/m/movies"], "ItemId": "m"}], [], ["films", "series"]

    def __call__(self, s, method, path, /, body=None, image=None, timeout=90, **q):
        if method != "GET":
            self.writes.append((method, path, q.get("name")))
        if path == "/Environment/DirectoryContents":
            return [{"Name": n} for n in self.sees]
        if path == "/Library/VirtualFolders":
            if method == "GET":
                return self.libraries
            if method == "POST":
                self.libraries.append({"Name": q["name"], "Locations": [body["LibraryOptions"]["PathInfos"][0]["Path"]], "ItemId": q["name"]})
            else:
                assert q["name"] != "Movies"; self.libraries = [v for v in self.libraries if v["Name"] != q["name"]]


class Test(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory(); self.addCleanup(t.cleanup); self.folder = t.name; coming.failed.clear()
        self.posters = mock.Mock(return_value=JPEG)
        p = mock.patch.object(coming, "poster", self.posters); p.start(); self.addCleanup(p.stop)

    def lists(self, films=("tt1", "tt2"), series=("tt5",)):
        return [{"id": "upcoming", "kind": "film", "name": "Coming to cinemas", "titles": [film(i) for i in films]},
                {"id": "series-upcoming", "kind": "series", "name": "Coming to TV", "titles": [film(i, season=2) for i in series]}]

    def names(self, part):
        return sorted(os.listdir(os.path.join(self.folder, "coming", part)))

    def test_files(self):
        one = coming.write(self.folder, self.lists())
        self.assertEqual(self.names("films"), ["Film tt1 (2027) [imdbid-tt1]", "Film tt2 (2027) [imdbid-tt2]"])
        self.assertEqual(self.names("films/Film tt1 (2027) [imdbid-tt1]"), ["Film tt1 (2027) [imdbid-tt1].bluray.disc", "movie.nfo", "poster.jpg"])
        self.assertEqual(self.names("series/Film tt5 (2027) [imdbid-tt5]"), ["poster.jpg", "tvshow.nfo"])
        nfo = open(os.path.join(self.folder, "coming/series/Film tt5 (2027) [imdbid-tt5]/tvshow.nfo"), encoding="utf-8").read()
        self.assertIn("Season 2: 5 March 2027.\n\nA &lt; B &amp; C", nfo)
        self.assertEqual(coming.write(self.folder, self.lists()), one); self.assertEqual(self.posters.call_count, 3)
        l = self.lists(films=["tt1"]); l[0]["titles"][0].update(title="New: name", released="2027-04-01")
        self.assertNotEqual(coming.write(self.folder, l), one)
        self.assertEqual(self.names("films"), ["Film tt1 (2027) [imdbid-tt1]"])  # the folder keeps its name, tt2 is gone

    def test_only_own_files_are_removed(self):
        coming.write(self.folder, self.lists()); base = os.path.join(self.folder, "coming", "films")
        os.mkdir(os.path.join(base, "Mine")); open(os.path.join(base, "Film tt1 (2027) [imdbid-tt1]", "film.mkv"), "w").close()
        coming.write(self.folder, [])
        self.assertEqual(self.names("films"), ["Film tt1 (2027) [imdbid-tt1]", "Mine"])
        self.assertIn("film.mkv", self.names("films/Film tt1 (2027) [imdbid-tt1]"))

    def test_names(self):
        self.assertEqual(coming.folder_name(film("tt1", title='../a: "b" [c]')), "a b c (2027) [imdbid-tt1]")
        self.assertEqual(coming.folder_name(film("tt1", title="???")), "tt1 (2027) [imdbid-tt1]")
        self.assertEqual([coming.place(p, "films") for p in ("/m/", "D:\\m")], ["/m/films", "D:\\m\\films"])
        self.assertEqual([coming.inside(*x) for x in (("/m/coming", "/m/coming/films/a"), ("/m/coming", "/m/coming2/a"), ("", "/m/a"))], [True, False, False])

    def test_libraries(self):
        jf = Fake(); go = lambda l, changed=False: coming.libraries(jf, KEY, "/m/coming", l, changed)
        self.assertEqual(go(self.lists()), 3)
        self.assertEqual([v["Locations"][0] for v in jf.libraries], ["/m/movies", "/m/coming/films", "/m/coming/series"])
        self.assertEqual(jf.writes[-1][1], "/Library/Refresh"); jf.writes.clear()
        go(self.lists()); self.assertEqual(jf.writes, [])
        go(self.lists(), True); self.assertEqual([w[1] for w in jf.writes], ["/Items/Coming to cinemas/Refresh", "/Items/Coming to TV/Refresh"])
        go(self.lists()[:1]); self.assertEqual(len(jf.libraries), 2)
        go([]); self.assertEqual([v["Name"] for v in jf.libraries], ["Movies"])
        jf.libraries[0]["Name"] = "coming to cinemas"; go(self.lists()); self.assertEqual(jf.libraries[1]["Name"], "Coming to cinemas (CatalogARR)")
        jf.sees = []
        with self.assertRaises(programs.UserError):
            go(self.lists())

    def test_turning_on(self):
        users.save(self.folder, "jellyfin.json", {"servers": [KEY]}); jf = Fake(); self.addCleanup(jellyfin.wake.clear)
        turn = lambda on, path: jellyfin.manage(self.folder, {"action": "coming", "on": on, "path": path}, [])
        with mock.patch.object(jellyfin, "call", jf), mock.patch.object(jellyfin, "update", lambda *a: {}) as _:
            for path in ("", "/", "media/coming"):
                with self.assertRaises(programs.UserError):
                    turn(True, path)
            jf.sees = ["films"]
            with self.assertRaises(programs.UserError):
                turn(True, "/m/coming")
            self.assertFalse(jellyfin.load(self.folder)["coming"]["on"])
            jf.sees = ["films", "series"]; turn(True, "/m/coming/")
            self.assertEqual(jellyfin.load(self.folder)["coming"], {"on": True, "path": "/m/coming"})
            given = []
            with mock.patch.object(jellyfin, "update", lambda f, s, l: given.append([x["id"] for x in l]) or {}), mock.patch.object(jellyfin.covers, "Image", None):
                other = {"id": "top", "kind": "film", "name": "Top", "titles": []}
                jellyfin.update_all(self.folder, [other, *self.lists()])
                self.assertEqual(given, [["top"]]); self.assertEqual(len(jf.libraries), 3)
                self.assertEqual({k: v for k, v in jellyfin.status(self.folder, [])["servers"][0].items() if k in ("coming", "error")}, {"coming": 3, "error": ""})
                turn(False, ""); jellyfin.update_all(self.folder, [other, *self.lists()])
                self.assertEqual(given[1], ["top", "upcoming", "series-upcoming"]); self.assertEqual(len(jf.libraries), 1); self.assertEqual(self.names("films"), [])

    def test_announced_are_not_in_library(self):
        x = lambda i, p: {"Id": i, "Type": "Movie", "Path": p, "ProviderIds": {"Imdb": i}}
        with mock.patch.object(jellyfin, "items", lambda *a, **k: [x("tt1", "/m/coming/films/a"), x("tt2", "/m/movies/b")]):
            self.assertEqual(list(jellyfin.find_titles(KEY, "u", "/m/coming")), [("film", "imdb", "tt2")])


if __name__ == "__main__":
    unittest.main()
