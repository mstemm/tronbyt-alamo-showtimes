"""Tests the app with Pixlet, against a fake Alamo Drafthouse server.

Each test evaluates Starlark expressions in a copy of the app whose clock is
fixed and whose feed URL points at the fake server.
"""
import json
import re
import shutil
import struct
import subprocess
import tempfile
import threading
import unittest
import zlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
STAR = ROOT / "alamo_showtimes.star"
NOW = 1798315200  # Sat 2026-12-26 20:00 UTC, noon in San Francisco
TODAY = "2026-12-26"
NEW_MISSION = "0801"

WHITE, TIME, FILM, SOLD = "#ffffff", "#5cd6ff", "#ffc233", "#a33333"

# Added to the app: walks a widget tree without recursion, which Starlark lacks.
HELPERS = '''
load("encoding/json.star", "json")

def find(root, kind):
    found = []
    todo = [root]
    for _ in range(100000):
        if not todo:
            return found
        w = todo.pop(0)
        if type(w) == kind:
            found.append(w)
        if "children" in dir(w):
            todo = list(w.children) + todo
        elif getattr(w, "child", None):
            todo.insert(0, w.child)
    fail("widget tree is too big")

def texts(root):
    return [[t.content, t.color] for t in find(root, "Text")]

def frame_top(frame):
    return -frame.children[1].pad[1]

def main(config):
    print("RESULT:" + json.encode(%s))
    return render.Root(child = render.Box())
'''


def png():
    """A 1x1 PNG."""
    def chunk(kind, data):
        body = kind + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(b"\0\xff\0\0")) + chunk(b"IEND", b""))


def presentation(slug, title, poster=None):
    images = [{"uri": poster}] if poster else []
    return {"slug": slug, "show": {"title": title, "posterImages": images}, "event": None}


def session(slug, local, utc="2026-12-27T03:00:00", **extra):
    """A showing on `local`'s date, by default at 7pm in San Francisco."""
    result = {
        "cinemaId": NEW_MISSION, "presentationSlug": slug, "status": "ONSALE", "isHidden": False,
        "businessDateClt": local[:10], "showTimeClt": local, "showTimeUtc": utc,
        "formatSlug": "2d-digital",
    }
    result.update(extra)
    return result


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        self.server.requests.append(self.path)
        if self.path.startswith("/poster"):
            status, kind, data = self.server.poster_status, "image/png", png()
        else:
            status, kind = self.server.feed_status, "application/json"
            data = json.dumps({"data": self.server.feed}).encode()
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


class AppTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not shutil.which("pixlet"):
            raise RuntimeError("these tests need pixlet: https://github.com/tronbyt/pixlet/releases")

    def setUp(self):
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.requests = []
        self.server.feed = {}
        self.server.feed_status = self.server.poster_status = 200
        self.base = "http://127.0.0.1:%d" % self.server.server_port
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def source(self, now):
        source = STAR.read_text(encoding="utf-8")
        for pattern, value in [
            (r'(?m)^FEED_URL = .*$', 'FEED_URL = "%s/market/%%s"' % self.base),
            (r"time\.now\(\)", "time.from_timestamp(%d)" % now),
        ]:
            source, count = re.subn(pattern, lambda _: value, source)
            self.assertGreater(count, 0, "the app no longer contains " + pattern)
        return source

    def pixlet(self, source, *args):
        """Renders `source` and returns (stdout, image)."""
        with tempfile.TemporaryDirectory() as folder:
            app, out = Path(folder) / "app", Path(folder) / "out.webp"
            app.mkdir()
            (app / STAR.name).write_text(source, encoding="utf-8")
            shutil.copy(str(ROOT / "manifest.yaml"), str(app))  # its supports2x enables -2
            result = subprocess.run(
                ["pixlet", "render", str(app), "-o", str(out)] + list(args),
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, encoding="utf-8", timeout=60)
            self.assertEqual(result.returncode, 0, result.stderr)
            return result.stdout, out.read_bytes()

    def star(self, expression, now=NOW, big=False):
        """The value of a Starlark expression that can use the app's functions."""
        source = self.source(now).replace("def main(", "def app_main(")
        out, _ = self.pixlet(source + HELPERS % expression, *(["-2"] if big else []))
        return json.loads(out.split("RESULT:", 1)[1])

    def shown(self, config=None, **kwargs):
        """The text of everything on the app's screen: header first, then the rest."""
        return [t for t, _ in self.star("texts(app_main(%r))" % (config or {}), **kwargs)]

    def movies(self, sessions, presentations):
        data = {"sessions": sessions, "presentations": presentations}
        got = self.star("[[m['title'], m['times']] for m in movies_for(%r, %r, %r, %r)]" % (
            data, NEW_MISSION, TODAY, "2026-12-26T20:00:00"))
        return [(title, [tuple(t) for t in times]) for title, times in got]


class LogicTest(AppTest):
    def test_format_time(self):
        cases = {"00:05": "12:05a", "09:30": "9:30a", "11:59": "11:59a",
                 "12:00": "12:00", "18:15": "6:15", "23:45": "11:45"}
        got = self.star("[format_time(t) for t in %r]" % ["2026-12-26T%s:00" % t for t in cases])
        self.assertEqual(got, list(cases.values()))

    def test_wrap(self):
        cases = [
            ("", 10, 3, []),
            ("Die Hard", 10, 3, ["Die Hard"]),
            ("The Lord of the Rings", 11, 3, ["The Lord of", "the Rings"]),
            ("Supercalifragilistic", 8, 3, ["Supercal", "ifragili", "stic"]),
            ("A Supercalif", 8, 3, ["A", "Supercal", "if"]),
            ("abcdefgh", 4, 3, ["abcd", "efgh"]),
            ("one two three four", 5, 2, ["one", "two"]),  # cut at max_lines
            ("Amélie é", 8, 3, ["Amélie é"]),  # counts characters, not bytes
        ]
        got = self.star("[wrap(t, w, n) for t, w, n in %r]" % [c[:3] for c in cases])
        self.assertEqual(got, [c[3] for c in cases])

    def test_poster_url(self):
        show = {"show": {"posterImages": [{"uri": "https://x/a.jpg?w=1080&q=80"}]}}
        event = {"show": None, "event": {"posterImage": {"uri": "https://x/b.jpg"}}}
        got = self.star("[poster_url(p, 15, 22) for p in %r]" % [show, event, {}])
        self.assertEqual(got, ["https://x/a.jpg?w=15&h=22&fit=crop&fm=png",
                               "https://x/b.jpg?w=15&h=22&fit=crop&fm=png", None])

    def test_title(self):
        got = self.star("[title_of(p) for p in %r]" % [
            {"show": {"title": "Show"}, "event": {"title": "Event"}, "slug": "slug"},
            {"show": None, "event": {"title": "Event"}, "slug": "slug"},
            {"slug": "slug"}, {}])
        self.assertEqual(got, ["Show", "Event", "slug", "?"])

    def test_target_day(self):
        def days(tz, now):
            return self.star("[target_day(%r, n).format('2006-01-02 Mon') for n in range(3)]" % tz, now=now)

        # 05:00 UTC on New Year's Day is still the evening before in Los Angeles.
        new_year = 1798779600
        self.assertEqual(days("America/Los_Angeles", new_year),
                         ["2026-12-31 Thu", "2027-01-01 Fri", "2027-01-02 Sat"])
        self.assertEqual(days("America/New_York", new_year),
                         ["2027-01-01 Fri", "2027-01-02 Sat", "2027-01-03 Sun"])

    def test_theaters(self):
        theaters = self.star("THEATERS")
        ids = [t[1] for t in theaters]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertIn(self.star("DEFAULT_THEATER"), ids)
        for _, _, _, _, short in theaters:
            # The header must fit "<label> TODAY" in 16 characters of tom-thumb.
            self.assertLessEqual(len(short + " TODAY"), 16, short)
        self.assertEqual(self.star("[find_theater('2501')[3], find_theater('nope')[1]]"),
                         ["Twin Cities: Woodbury", ids[0]])


class MoviesTest(AppTest):
    def test_filters_sessions(self):
        at = TODAY + "T19:00:00"
        keep = session("keep", at)
        drop = [
            session("drop", at, cinemaId="0803"),
            session("drop", "2026-12-27T19:00:00"),
            session("drop", at, isHidden=True),
            session("drop", at, status="PAST"),
            session("drop", TODAY + "T11:00:00", utc="2026-12-26T19:00:00"),  # already started
            session("unknown", at),  # no such presentation
        ]
        got = self.movies(drop + [keep], [presentation("keep", "Keep"), presentation("drop", "Drop")])
        self.assertEqual(got, [("Keep", [(at, TIME)])])

    def test_groups_by_title_and_sorts(self):
        got = self.movies(
            [session("b", TODAY + "T20:00:00"), session("c", TODAY + "T18:00:00"),
             session("b-party", TODAY + "T17:00:00"), session("a", TODAY + "T18:00:00")],
            [presentation("a", "A"), presentation("b", "B"),
             presentation("b-party", "B"), presentation("c", "C")])
        self.assertEqual(got, [
            ("B", [(TODAY + "T17:00:00", TIME), (TODAY + "T20:00:00", TIME)]),
            ("A", [(TODAY + "T18:00:00", TIME)]),
            ("C", [(TODAY + "T18:00:00", TIME)]),
        ])

    def test_colors(self):
        got = self.movies(
            [session("m", TODAY + "T17:00:00"),
             session("m", TODAY + "T18:00:00", formatSlug="35mm"),
             session("m", TODAY + "T19:00:00", formatSlug="70mm-film"),
             session("m", TODAY + "T20:00:00", status="SOLDOUT", formatSlug="35mm"),
             session("m", TODAY + "T21:00:00", formatSlug=None)],
            [presentation("m", "M")])
        self.assertEqual([color for _, color in got[0][1]], [TIME, FILM, FILM, SOLD, TIME])

    def test_same_time_on_two_screens(self):
        at = TODAY + "T19:00:00"
        sold = session("m", at, status="SOLDOUT")
        for sessions in ([sold, session("m", at)], [session("m", at), sold]):
            self.assertEqual(self.movies(sessions, [presentation("m", "M")]), [("M", [(at, TIME)])])

    def test_empty_feed(self):
        self.assertEqual(self.star("movies_for({}, '0801', '2026-12-26', '')"), [])


class LayoutTest(AppTest):
    def test_time_rows_wrap(self):
        times = [("2026-12-26T%d:00:00" % h, TIME) for h in (13, 14, 15, 22)]
        # Each short time is 16 px wide with 3 px between: two fit in 35 px, not in 34.
        rows = "[[t.content for w in row for t in find(w, 'Text')] for row in time_rows(%r, %d, layout())]"
        self.assertEqual(self.star(rows % (times, 35)), [["1:00", "2:00"], ["3:00"], ["10:00"]])
        self.assertEqual(self.star(rows % (times, 34)), [["1:00"], ["2:00"], ["3:00"], ["10:00"]])

    def test_scroller(self):
        def frames(heights):
            """The scroll position of every frame, or None if the list does not scroll."""
            return self.star(
                "(lambda s: [frame_top(f) for f in s.children] if type(s) == 'Animation' else None)"
                "(scroller([(render.Box(width = 64, height = h), h) for h in %r], 64, 26, layout()))" % heights)

        self.assertIsNone(frames([28]))  # only the trailing gap is hidden
        self.assertEqual(frames([38]), [0] * 25 + list(range(1, 10)) + [10] * 25)
        self.assertLessEqual(len(frames([9000])), 2000)  # Pixlet's limit


class ScreenTest(AppTest):
    def feed(self, day=TODAY):
        self.server.feed = {
            "presentations": [presentation("m", "Die Hard", self.base + "/poster.jpg?w=1080")],
            "sessions": [session("m", day + "T19:00:00", utc=day + "T23:59:00")],
        }

    def test_shows_movies(self):
        self.feed()
        got = self.star("texts(app_main({}))")
        self.assertEqual(got, [["SF TODAY", "#ff3b30"], ["Die Hard", WHITE], ["7:00", TIME]])
        self.assertEqual(self.server.requests,
                         ["/market/sf", "/poster.jpg?w=15&h=22&fit=crop&fm=png"])

    def test_big_display_gets_bigger_posters(self):
        self.feed()
        self.assertEqual(self.shown(big=True), ["SF TODAY", "Die Hard", "7:00"])
        self.assertEqual(self.server.requests[-1], "/poster.jpg?w=30&h=44&fit=crop&fm=png")

    def test_settings(self):
        self.feed("2026-12-28")
        self.assertEqual(self.shown({"day": "2"}), ["SF MON", "Die Hard", "7:00"])
        self.assertEqual(self.star("app_main({'day': '2', 'speed': '50'}).delay"), 50)
        self.shown({"theater": "2501"})
        self.assertEqual(urlsplit(self.server.requests[-1]).path, "/market/twin-cities")

    def test_messages(self):
        def message(config):
            return self.star("(lambda r: [texts(r)[0][0], find(r, 'WrappedText')[0].content])(app_main(%r))" % config)

        self.assertEqual(message({}), ["SF TODAY", "No more shows"])
        self.assertEqual(message({"day": "1"}), ["SF TMRW", "No shows listed"])
        self.server.feed_status = 503
        self.assertEqual(message({}), ["SF TODAY", "Alamo error 503"])

    def test_missing_poster(self):
        self.feed()
        self.server.poster_status = 404
        self.assertEqual(self.star("len(find(app_main({}), 'Image'))"), 0)
        self.assertEqual(self.shown(), ["SF TODAY", "Die Hard", "7:00"])

    def test_renders_an_image(self):
        """The app itself renders at both sizes, with settings given as a real config."""
        self.feed()
        for args, size in ([], (64, 32)), (["-2"], (128, 64)):
            _, image = self.pixlet(self.source(NOW), "theater=0801", "day=0", "speed=80", *args)
            self.assertEqual((image[:4], image[8:12]), (b"RIFF", b"WEBP"))
            self.assertEqual(self.canvas_size(image), size)

    @staticmethod
    def canvas_size(image):
        kind, data = image[12:16], image[20:]
        if kind == b"VP8X":
            return (int.from_bytes(data[4:7], "little") + 1, int.from_bytes(data[7:10], "little") + 1)
        assert kind == b"VP8L", kind
        bits = int.from_bytes(data[1:5], "little")
        return ((bits & 0x3FFF) + 1, (bits >> 14 & 0x3FFF) + 1)

    def test_schema(self):
        out = subprocess.run(["pixlet", "schema", str(STAR)], stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE, encoding="utf-8", timeout=60)
        self.assertEqual(out.returncode, 0, out.stderr)
        for name in ("theater", "day", "speed"):
            self.assertIn('"%s"' % name, out.stdout)


if __name__ == "__main__":
    unittest.main()
