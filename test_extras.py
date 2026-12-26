import os, tempfile, unittest, urllib.error
from unittest import mock
import extras, refresh, search, test_search

v = lambda **k: {a: {"value": b} for a, b in k.items()}
RT, MC = "http://www.wikidata.org/entity/" + extras.TOMATOES, "http://www.wikidata.org/entity/" + extras.METACRITIC


def wikidata(q):
    if "P18" in q:
        return [v(i="nm0000158", p="http://commons.wikimedia.org/wiki/Special:FilePath/Tom%20Hanks.jpg")]
    return [v(i="tt0000001", by=RT, s="70%", t="2020-01-01"), v(i="tt0000001", by=RT, s="75%", t="2024-01-01"), v(i="tt0000001", by=RT, s="8.1/10", t="2025-01-01"), v(i="tt0000001", by=MC, s="82/100"),
            v(i="tt0000001", rt="m/big_one_long"), v(i="tt0000001", rt="m/big"), v(i="tt0000003", by=MC, s="900/100")]


class Extras(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory(); self.addCleanup(t.cleanup); self.folder = t.name
        extras.queue.clear(); search.rows.cache_clear()

    def test_about(self):
        a = extras.about(self.folder, "tt0000001", "film")  # without the search data
        self.assertEqual((a["cast"], a["rt"], a["pending"], extras.queue), ([], None, True, {1: "film"}))
        test_search.make(self.folder)
        a = extras.about(self.folder, "tt0000001", "film")
        self.assertEqual(a["cast"], [{"id": "nm0000158", "name": "Tom Hanks", "photo": ""}])
        self.assertEqual([[p["id"] for p in a[k]] for k in ("director", "writer")], [["nm0000009"], ["nm0000009"]])
        with mock.patch.object(refresh, "wikidata", wikidata), mock.patch.object(extras.time, "sleep"), mock.patch.object(extras, "ask_viewers", lambda i: (8.9, "https://www.tvmaze.com/shows/1/x")):
            extras.fetch(self.folder, {1: "film", 3: "series"})
        a = extras.about(self.folder, "tt0000001", "film")
        self.assertEqual({k: a[k] for k in ("rt", "mc", "rtPage", "mcPage", "viewers", "pending")}, {"rt": 75, "mc": 82, "rtPage": "m/big", "mcPage": "", "viewers": None, "pending": False})
        self.assertEqual(a["cast"][0]["photo"], "Tom Hanks.jpg")
        a = extras.about(self.folder, "tt0000003", "series")
        self.assertEqual((a["viewers"], a["viewersPage"], a["mc"], a["pending"]), (8.9, "https://www.tvmaze.com/shows/1/x", None, False))

    def test_scores(self):
        self.assertEqual((extras.scores(self.folder, {1: "film", 3: "series"}), extras.queue), ({}, {1: "film", 3: "series"}))
        with mock.patch.object(refresh, "wikidata", wikidata), mock.patch.object(extras.time, "sleep"), mock.patch.object(extras, "ask_viewers", lambda i: (8.9, "")):
            extras.fetch(self.folder, {1: "film", 3: "series"})
        extras.queue.clear()
        self.assertEqual((extras.scores(self.folder, {1: "film", 3: "series", 4: "film"}), extras.queue), ({"tt0000001": [75, 82, None], "tt0000003": [None, None, 8.9]}, {4: "film"}))

    def test_asked_once(self):
        test_search.make(self.folder); asked = []
        with mock.patch.object(refresh, "wikidata", lambda q: asked.append(q) or []), mock.patch.object(extras.time, "sleep"):
            self.assertEqual(extras.outdated(self.folder, {1: "film", 2: "film"}), [1, 2])
            extras.fetch(self.folder, {1: "film", 2: "film"}); extras.fetch(self.folder, {1: "film", 2: "film"})
        self.assertEqual((len(asked), extras.outdated(self.folder, {1: "film", 2: "film"})), (2, []))
        self.assertFalse(extras.about(self.folder, "tt0000001", "film")["pending"])  # nothing found is an answer too

    def test_viewers(self):
        def answer(code):
            def f(url): raise urllib.error.HTTPError(url, code, "", {}, None)
            return f
        with mock.patch.object(extras.time, "sleep"):
            with mock.patch.object(refresh, "open_url", answer(404)):
                self.assertEqual(extras.ask_viewers(1), (None, ""))
            with mock.patch.object(refresh, "open_url", answer(429)), self.assertRaises(urllib.error.HTTPError):
                extras.ask_viewers(1)

    def test_old_database(self):
        test_search.make(self.folder); self.assertEqual(search.version(self.folder), search.VERSION)
        with search.closing(search.sqlite3.connect(os.path.join(self.folder, search.DB))) as d:
            d.execute("PRAGMA user_version = 0"); d.commit()
        self.assertEqual(search.people_of(self.folder, 1), [])
        built = []
        with mock.patch.object(search, "build", lambda p: built.append(p) or [0, 0, 0]), self.assertRaises(ValueError):
            search.renew(self.folder)
        self.assertEqual(len(built), 1)


if __name__ == "__main__":
    unittest.main()
