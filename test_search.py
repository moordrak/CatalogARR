import gzip, io, json, os, sqlite3, tempfile, time, unittest, urllib.parse
from unittest import mock
import refresh, search, test_web, web

FILES = {
    "title.ratings": ["tconst\taverageRating\tnumVotes", "tt0000001\t8.0\t50000", "tt0000002\t6.0\t2000", "tt0000003\t9.0\t1500", "tt0000004\t9.0\t99", "tt0000005\t7.0\t5000", "tt0000006\t7.0\t5000", "tt0000007\t9.9\t5000"],
    "title.basics": ["tconst\ttitleType\tprimaryTitle\toriginalTitle\tisAdult\tstartYear\tendYear\truntimeMinutes\tgenres",
                     "tt0000001\tmovie\tBig \"One\tx\t0\t1994\t\\N\t142\tDrama,War", "tt0000002\ttvMovie\tNewer\tx\t0\t2020\t\\N\t1\t\\N", "tt0000003\ttvMiniSeries\tShow\tx\t0\t2001\t\\N\t1\tWar",
                     "tt0000004\tmovie\tUnknown\tx\t0\t1990\t\\N\t1\tDrama", "tt0000005\tvideoGame\tGame\tx\t0\t1990\t\\N\t1\tDrama", "tt0000006\tmovie\tAdult\tx\t1\t1990\t\\N\t1\tDrama", "tt0000007\tmovie\tOther\tx\t0\t\\N\t\\N\t1\tDrama"],
    "title.principals": ["tconst\tordering\tnconst\tcategory\tjob\tcharacters", "tt0000001\t1\tnm0000158\tactor\t\\N\t[\"A\"]", "tt0000001\t2\tnm0000158\tactor\t\\N\t[\"B\"]", "tt0000001\t3\tnm0000009\tdirector\t\\N\t\\N",
                         "tt0000002\t1\tnm0000158\tactor\t\\N\t\\N", "tt0000002\t2\tnm0000158\tdirector\t\\N\t\\N", "tt0000003\t1\tnm0000158\tactor\t\\N\t\\N", "tt0000004\t1\tnm0000158\tactor\t\\N\t\\N",
                         "tt0000005\t1\tnm0000158\tactor\t\\N\t\\N", "tt0000006\t1\tnm0000158\tactor\t\\N\t\\N", "tt0000001\t4\tnm0000009\twriter\t\\N\t\\N", "tt0000007\t1\tnm0000158\tself\t\\N\t\\N", "tt0000007\t2\tnm12345678\tactress\t\\N\t\\N"],
    "name.basics": ["nconst\tprimaryName\tbirthYear\tdeathYear\tprimaryProfession\tknownForTitles", "nm0000158\tTom Hanks\t1956\t\\N\tactor\t\\N", "nm0000009\tTom Đurić O'Hara\t\\N\t\\N\tdirector\t\\N", "nm12345678\tPenélope Ábc\t1974\t\\N\tactress\t\\N", "nm0000777\tTom Nobody\t\\N\t\\N\tactor\t\\N"]}


def make(folder):
    opened = lambda url: io.BytesIO(gzip.compress(("\n".join(FILES[url.rsplit("/", 1)[1][:-7]]) + "\n").encode()))
    with mock.patch.object(refresh, "open_url", opened):
        return search.build(os.path.join(folder, search.DB))


def origins(folder, *rows):
    with search.closing(sqlite3.connect(os.path.join(folder, search.ORIGINS))) as d:
        d.execute("CREATE TABLE IF NOT EXISTS origins (id INTEGER PRIMARY KEY, languages TEXT, countries TEXT, asked INTEGER)")
        d.executemany("INSERT INTO origins VALUES (?, ?, ?, ?)", rows); d.commit()


TOM = {"id": "nm0000158", "name": "Tom Hanks", "role": "actor"}


class Search(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory(); self.addCleanup(t.cleanup); self.folder = t.name
        search.rows.cache_clear()

    def test_people(self):
        self.assertIsNone(search.people(self.folder, "tom"))
        self.assertEqual(make(self.folder), [4, 7, 3])
        names = lambda q: [p["name"] for p in search.people(self.folder, q)]
        self.assertEqual((search.person(self.folder, 158), search.person(self.folder, 999)), (search.people(self.folder, "hanks")[:1], []))
        self.assertEqual(names("tom"), ["Tom Hanks", "Tom Đurić O'Hara"])
        self.assertEqual((names("HANKS to"), names("anks"), names("penelope"), names("djuric"), names("duric ohara"), names("%"), names("t")), (["Tom Hanks"], [], ["Penélope Ábc"], [], ["Tom Đurić O'Hara"], [], []))
        self.assertEqual(search.people(self.folder, "hanks")[0], {"id": "nm0000158", "name": "Tom Hanks", "born": 1956, "known": ['Big "One', "Newer", "Show"], "roles": {"actor": {"film": 2, "series": 1}, "director": {"film": 1, "series": 0}}})

    def test_find(self):
        make(self.folder); origins(self.folder, (1, "|English|", "|United States|", 0), (2, "|French|German|", "|France|", 0), (3, "", "", 0))
        ids = lambda **l: [int(f["id"][2:]) for f in search.find(self.folder, {"kind": "film", "sort": "votes", "count": 10, **l})[0]]
        self.assertEqual(ids(), [1, 7, 2])
        self.assertEqual((ids(sort="rating"), ids(sort="year"), ids(sort="oldest")), ([1, 7, 2], [2, 1, 7], [7, 1, 2]))
        self.assertEqual(ids(kind="series"), [3])
        for filters, expected in (({"person": TOM}, [1, 2]), ({"person": {**TOM, "role": ""}}, [1, 2]), ({"person": {**TOM, "role": "director"}}, [2]), ({"person": {**TOM, "id": "nm0000009", "role": "writer"}}, [1]), ({"genre": "War"}, [1]), ({"genre": "Wa"}, []), ({"title": "one BIG"}, [1]), ({"title": "%"}, []), ({"title": "_"}, []), ({"title": "e", "to": 2000}, [1]),
                                  ({"from": 1995}, [2]), ({"to": 2000}, [1]), ({"rating": 8.0}, [1, 7]), ({"votes": 5000}, [1, 7]), ({"shortest": 100}, [1]), ({"longest": 100}, [7, 2]), ({"form": "tvMovie"}, [2]), ({"language": "German"}, [2]), ({"language": "Germ"}, []),
                                  ({"country": "United States"}, [1]), ({"country": "France", "language": "French", "person": TOM, "from": 2020, "to": 2020}, [2]), ({"language": "French", "genre": "War"}, [])):
            self.assertEqual(ids(**filters), expected, filters)
        self.assertEqual(search.find(self.folder, {"kind": "film", "sort": "votes", "count": 1})[1], 3)
        f = search.find(self.folder, {"kind": "film", "sort": "votes", "count": 1})[0][0]
        self.assertEqual(f, {"id": "tt0000001", "kind": "film", "title": 'Big "One', "year": 1994, "genres": ["Drama", "War"], "rating": 8.0, "votes": 50000})
        self.assertEqual((search.one_title(self.folder, "tt0000003")["title"], search.one_title(self.folder, "tt0000004"), search.one_title(self.folder, "x")), ("Show", None, None))

    def test_without_origins(self):
        make(self.folder)
        self.assertEqual(search.find(self.folder, {"kind": "film", "sort": "votes", "count": 10, "language": "English"}), ([], 0))
        self.assertEqual(search.choices(self.folder), {"languages": [], "countries": []})

    def test_origins(self):
        search.fill_origins(self.folder); self.assertEqual(os.listdir(self.folder), [])
        make(self.folder); origins(self.folder, (2, "|French|", "", 0), (3, "", "", 0), (7, "", "", int(time.time())))
        asked, v = [], lambda **k: {a: {"value": b} for a, b in k.items()}
        answer = [v(i="tt0000001", language="American English"), v(i="tt0000001", language="English"), v(i="tt0000001", country="United States"), v(i="tt0000001", country="Canada"), v(i="tt0000003", language="no linguistic content")]
        with mock.patch.object(refresh, "wikidata", lambda q: asked.append(q) or answer), mock.patch.object(search.time, "sleep"), mock.patch("builtins.print"):
            search.fill_origins(self.folder)
        self.assertEqual(len(asked), 1)
        self.assertEqual([("tt%07d" % i in asked[0]) for i in (1, 2, 3, 7)], [True, False, True, False])
        self.assertEqual(search.ask(self.folder, "SELECT id, languages, countries FROM origins"), [(1, "|English|", "|Canada|United States|"), (2, "|French|", ""), (3, "", ""), (7, "", "")])

    def test_origins_with_a_broken_connection(self):
        make(self.folder); calls = []
        def answer(q):
            calls.append(q)
            if len(calls) == 1:
                raise search.http.client.IncompleteRead(b"x")
            return []
        with mock.patch.object(refresh, "wikidata", answer), mock.patch.object(search.time, "sleep"), mock.patch("builtins.print"):
            search.fill_origins(self.folder, part=1)
            self.assertEqual((len(calls), len(search.ask(self.folder, "SELECT id FROM origins"))), (4, 3))
            search.fill_origins(self.folder, part=1)  # the next day only what is missing
        self.assertEqual((len(calls), len(search.ask(self.folder, "SELECT id FROM origins"))), (5, 4))

    def test_choices(self):
        make(self.folder); origins(self.folder, *((i, "|English|French|" if i < 5 else "|English|", "|France|", 0) for i in range(5)), (9, "|French|", "", 0), (10, "|Rare|", "", 0))
        self.assertEqual(search.choices(self.folder), {"languages": ["English", "French"], "countries": ["France"]})

    def test_clean(self):
        self.assertEqual(search.clean({"person": {**TOM, "x": 1}, "rating": 7.5, "votes": None, "language": "", "x": 1, "form": "movie"}, "film"), {"person": TOM, "form": "movie", "rating": 7.5})
        for bad in ({"person": {**TOM, "id": "tt1"}}, {"person": {**TOM, "role": "x"}}, {"person": {**TOM, "name": ""}}, {"person": "x"}, {"rating": 11}, {"rating": "7"}, {"rating": True}, {"votes": 99}, {"votes": 5000.5}, {"form": "tvSeries"}, {"shortest": 100, "longest": 90}, {"language": ["x"]}, {"country": "x" * 61}):
            with self.assertRaises((ValueError, TypeError, KeyError), msg=bad):
                search.clean(bad, "film")

    def test_renewal(self):
        calls = []
        with mock.patch.object(search, "build", lambda p: calls.append(p) or open(p, "w").close() or [1, 1, 5000]):
            search.renew(self.folder); search.renew(self.folder)
            self.assertEqual(len(calls), 1)
            for n in ("imdb.db", "imdb.tried"):
                os.utime(os.path.join(self.folder, n), (1, 1))
            search.renew(self.folder)
        self.assertEqual(len(calls), 2)
        os.utime(os.path.join(self.folder, "imdb.db"), (1, 1)); os.utime(os.path.join(self.folder, "imdb.tried"), (1, 1))
        with mock.patch.object(search, "build", lambda p: open(p, "w").close() or [1, 1, 5]), self.assertRaises(ValueError):
            search.renew(self.folder)
        self.assertEqual(sorted(os.listdir(self.folder)), ["imdb.db", "imdb.tried"])

    def test_details(self):
        asked = []
        got = {"tt1": {"description": "D", "genres": ["x"], "tvdb": None}, "tt2": None, "tt3": {"description": "", "tvdb": 7}}
        with mock.patch.object(refresh, "fetch_details", lambda k, i, t: asked.append(i) or (i, got[i])), mock.patch.object(refresh, "tvdb", lambda i: 55), \
             mock.patch.object(refresh, "links", lambda ids, fresh, known: known.update(tt1={"lang": ["English"], "rt": None})):
            for _ in range(2):
                search.complete(self.folder, [{"id": "tt1", "kind": "series"}, {"id": "tt2", "kind": "film"}, {"id": "tt3", "kind": "series"}])
        self.assertEqual(search.details(self.folder), {"tt1": {"description": "D", "tvdb": 55, "lang": ["English"]}, "tt3": {"tvdb": 7}})
        self.assertEqual(sorted(asked), ["tt1", "tt2", "tt2", "tt3"])


class Page(test_web.Test):
    """All tests of the page again with the search database, and the saved searches."""
    def setUp(self):
        super().setUp(); search.rows.cache_clear(); make(self.folder)

    def find(self, **q):
        return self.ask("/search?q=" + urllib.parse.quote(json.dumps({"kind": "film", "sort": "votes", "count": 250, **q})))

    def test_search(self):
        self.assertEqual([p["id"] for p in self.ask("/people?q=tom%20h")[1]], ["nm0000158"])
        d = self.find(person=TOM, rating=None, language="")[1]
        self.assertEqual(([f["id"] for f in d["titles"]], d["count"], d["play"]), (["tt0000001", "tt0000002"], 2, []))
        for bad in ({"sort": "x"}, {"sort": None}, {"kind": "x"}, {"rating": 20}, {"from": 2000, "to": 1990}, {"count": 5000}, {"person": {"id": "x"}}, {"genre": "'"}):
            self.assertEqual(self.find(**bad)[0], 400, bad)
        self.assertEqual((self.ask("/search")[0], self.ask("/search?q=[]")[0], self.ask("/search?q=1")[0]), (400, 400, 400))
        self.assertEqual(self.ask("/choices")[1], {"languages": [], "countries": []})
        self.ask("/my-list", {"add": ["tt0000003", "tt0000001"]})  # not on any list
        self.assertEqual([f["imdb_id"] for f in self.ask(self.my_list + "my-list.json")[1]], ["tt0000001"])
        os.remove(os.path.join(self.folder, search.DB))
        self.assertEqual((self.ask("/people?q=tom")[0], self.find()[0]), (503, 503))
        self.cookie = None
        self.assertEqual((self.ask("/people?q=tom")[0], self.find()[0], self.ask("/choices")[0]), (401, 401, 401))

    def test_saved_search(self):
        s = {"top": 250, "series_top": 250}
        l = {"name": "Tom Hanks", "count": 50, "kind": "film", "sort": "year", "person": TOM}
        p = self.ask("/settings", {**s, "lists": [l, {**l, "kind": "series"}, {"name": "Long war", "kind": "film", "genre": "War", "shortest": 120, "count": 5, "sort": "rating"}]})[1]
        self.assertEqual([(x["id"], x["kind"], x.get("person"), x["sort"], x.get("shortest")) for x in p["lists"]], [("tom-hanks", "film", TOM, "year", None), ("tom-hanks-2", "series", TOM, "year", None), ("long-war", "film", None, "rating", 120)])
        self.assertEqual([f["imdb_id"] for f in self.ask("/list/tom-hanks.json")[1]], ["tt0000002", "tt0000001"])
        self.assertEqual([f["imdb_id"] for f in self.ask("/list/long-war.json")[1]], ["tt0000001"])
        self.assertEqual(self.ask("/list/tom-hanks-2.json")[1], [])  # no TVDB id yet
        refresh.save(os.path.join(self.folder, search.DETAILS), {"tt0000003": {"tvdb": 9, "description": "D"}})
        self.assertEqual(self.ask("/list/tom-hanks-2.json")[1], [{"title": "Show", "tvdbId": 9, "imdbId": "tt0000003"}])
        # the search stays the same; the order, the genre and the years can change; what an older page does not send stays as it was
        p["lists"][0].update(person={**TOM, "id": "nm0000009"}, sort="votes", genre="War"); del p["lists"][1]["person"], p["lists"][1]["sort"]; p["lists"][2]["shortest"] = 1
        p = self.ask("/settings", p)[1]
        self.assertEqual([(x.get("person"), x["sort"], x.get("shortest")) for x in p["lists"]], [(TOM, "votes", None), (TOM, "year", None), (None, "rating", 120)])
        self.assertEqual([f["imdb_id"] for f in self.ask("/list/tom-hanks.json")[1]], ["tt0000001"])
        self.assertEqual([x["name"] for x in web.shared_lists(self.folder) if x["id"].startswith("tom")], ["Tom Hanks", "Tom Hanks"])
        for bad in ({"sort": "x"}, {"person": {**TOM, "id": "tt1"}}, {"person": "x"}, {"rating": 11}):
            self.assertEqual(self.ask("/settings", {**s, "lists": [{**l, **bad}]})[0], 400, bad)


if __name__ == "__main__":
    unittest.main()
