import io, os, tempfile, threading, unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import covers


class Posters(BaseHTTPRequestHandler):
    def do_GET(self):
        s = self.server; s.asked.append(self.path)
        if s.code != 200 or "missing" in self.path:
            self.send_response(404 if "missing" in self.path else s.code); self.end_headers(); return
        b = io.BytesIO(); covers.Image.new("RGB", (500, 750), (len(self.path) * 40 % 256, 90, 160)).save(b, "WEBP")
        self.send_response(200); self.end_headers(); self.wfile.write(b"not an image" if "broken" in self.path else b.getvalue())

    def log_message(self, *a):
        pass


@unittest.skipUnless(covers.Image, "Pillow is not installed")
class Test(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory(); self.addCleanup(t.cleanup); self.folder = t.name
        self.s = ThreadingHTTPServer(("127.0.0.1", 0), Posters); self.s.__dict__.update(asked=[], code=200)
        threading.Thread(target=self.s.serve_forever, kwargs={"poll_interval": .02}, daemon=True).start(); self.addCleanup(self.s.server_close); self.addCleanup(self.s.shutdown)

    def list(self, *names, **k):
        return {"id": "top", "kind": "film", "name": "Top 250", "titles": [{"id": n, "poster": "http://127.0.0.1:%d/%s" % (self.s.server_port, n)} for n in names], **k}

    def test_cover(self):
        l = self.list("a", "bb", "missing", "broken")
        b = covers.cover(self.folder, l); im = covers.Image.open(io.BytesIO(b)); im.load()
        self.assertEqual((im.format, im.size), ("JPEG", (800, 1200))); self.assertEqual(len(self.s.asked), 4)
        self.assertEqual(covers.cover(self.folder, l), b); covers.cover(self.folder, {**l, "name": "Other"}); self.assertEqual(len(self.s.asked), 4)  # each poster only once
        covers.clean(self.folder, [self.list("a")]); self.assertEqual(len(os.listdir(self.folder + "/covers")), 1)

    def test_no_posters(self):
        self.assertIsNone(covers.cover(self.folder, self.list("missing"))); self.assertIsNone(covers.cover(self.folder, self.list()))
        self.s.code = 503
        with self.assertRaises(covers.Unavailable):
            covers.cover(self.folder, self.list("a"))
        self.s.code = 200; self.assertTrue(covers.cover(self.folder, self.list("a")))

    def test_words(self):
        w = lambda n, k="film": covers.words({"name": n, "kind": k})
        self.assertEqual([w("Top 250"), w("Top 250", "series"), w("Top 100 horrors"), w("Popular"), w("Topaz 3")], [("TOP", "250", "FILMS"), ("TOP", "250", "SERIES"), ("TOP", "100", "HORRORS"), ("", "POPULAR", "FILMS"), ("", "TOPAZ 3", "FILMS")])
        self.assertEqual(covers.split("ROTTEN TOMATOES"), ["ROTTEN", "TOMATOES"])

    def test_any_name(self):
        for n in ("X", "W" * 40, "a b c d e f g h i j k l m n o p q r s t", "Čudni ŽANR đak & <b>", "电影", "Top 1000 " + "W" * 31):
            self.assertTrue(covers.cover(self.folder, self.list("a", name=n)))

    def test_signature(self):
        l = self.list("a"); s = covers.signature(l)
        self.assertEqual(s, covers.signature(dict(l))); self.assertEqual(len({s, covers.signature({**l, "name": "Y"}), covers.signature({**l, "genre": "Horror"}), covers.signature(self.list("b"))}), 4)
