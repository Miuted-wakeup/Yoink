import copy
import shutil
import subprocess
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import yt_dlp

from engine import core, sources
from engine.core import DownloadCancelledError, DownloadOptions
from engine.media import MediaItem, MediaKind, merge_probes

ROUTES = {
    "/photo.jpg": ("image/jpeg", b"\xff\xd8photo"),
    "/mislabeled.jpg": ("image/png", b"\x89PNGdata"),
    "/noext": ("image/gif", b"GIF89a"),
    "/sound.mp3": ("audio/mpeg", b"\x00\x00\x00\x18ftypM4A \x00\x00\x02\x00"),
    "/page": ("text/html", b"<html>login</html>"),
    "/post": (
        "text/html; charset=utf-8",
        b'<html><head><meta property="og:title" content="A &amp; B">'
        b'<meta property="og:image" content="/a.webp">'
        b'<meta property="og:image" content="/a.gif">'
        b'<meta property="og:video" content="https://x.test/embed"></head></html>',
    ),
}


# Imgur: the good MP4 declares no height; the only declared height is a heavy GIF.
IMGUR_FORMATS = [
    {"format_id": "gif", "ext": "gif", "height": 390, "acodec": "none", "preference": -10,
     "url": "https://x.test/a.gif"},
    {"format_id": "mp4", "ext": "mp4", "url": "https://x.test/a.mp4"},
]


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path not in ROUTES:
            self.send_error(404)
            return
        content_type, body = ROUTES[self.path]
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


class HttpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.base = f"http://127.0.0.1:{cls.server.server_port}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)

    def item(self, path, **kwargs):
        return MediaItem(MediaKind.IMAGE, url=self.base + path, **kwargs)

    def test_download_writes_the_file(self):
        seen = []
        target = sources.download_file(self.item("/photo.jpg", ext="jpg"), self.folder, seen.append)
        self.assertEqual(target.name, "file.jpg")
        self.assertEqual(target.read_bytes(), ROUTES["/photo.jpg"][1])
        self.assertEqual(seen[-1]["percent"], 100.0)

    def test_extension_follows_the_content_type(self):
        wrong = sources.download_file(self.item("/mislabeled.jpg", ext="jpg"), self.folder)
        self.assertEqual(wrong.suffix, ".png")
        missing = sources.download_file(self.item("/noext"), self.folder, stem="other")
        self.assertEqual(missing.name, "other.gif")

    def test_extension_follows_the_bytes_when_the_server_mislabels_them(self):
        # TikTok serves AAC in an M4A container as "audio/mpeg" with an .mp3 name.
        item = MediaItem(MediaKind.AUDIO, url=self.base + "/sound.mp3", ext="mp3")
        self.assertEqual(sources.download_file(item, self.folder).suffix, ".m4a")

    def test_fallback_is_used_when_the_main_url_fails(self):
        item = self.item("/gone.jpg", fallback=[self.base + "/photo.jpg"])
        self.assertEqual(sources.download_file(item, self.folder).suffix, ".jpg")

    def test_web_pages_are_rejected_without_leftovers(self):
        with self.assertRaises(sources.DownloadFailed):
            sources.download_file(self.item("/page"), self.folder)
        self.assertEqual(list(self.folder.iterdir()), [])

    def test_non_http_urls_are_ignored(self):
        item = MediaItem(MediaKind.IMAGE, url="file:///C:/Windows/win.ini")
        with self.assertRaises(sources.DownloadFailed):
            sources.download_file(item, self.folder)

    def test_cancel_removes_the_partial_file(self):
        event = threading.Event()
        with self.assertRaises(DownloadCancelledError):
            # Cancel while the file is being written.
            sources.download_file(
                self.item("/photo.jpg"), self.folder, lambda _: event.set(), event
            )
        self.assertEqual(list(self.folder.iterdir()), [])

    def test_opengraph_prefers_the_gif_and_ignores_embeds(self):
        result = sources.probe_opengraph(self.base + "/post")
        self.assertEqual(result.title, "A & B")
        self.assertEqual([(i.kind, i.url) for i in result.items],
                         [(MediaKind.GIF, self.base + "/a.gif")])

    def test_direct_media_url_is_an_item(self):
        result = sources.probe_opengraph(self.base + "/photo.jpg")
        self.assertEqual((result.items[0].kind, result.items[0].ext), (MediaKind.IMAGE, "jpg"))


class AdapterTests(unittest.TestCase):
    def test_gallery_messages_become_items(self):
        item = sources.gallery_item(
            "ytdl:https://x.test/v", {"_fallback": iter(["https://x.test/v.mp4"]), "width": "0"}
        )
        self.assertEqual((item.engine, item.kind, item.width), ("ytdl", MediaKind.VIDEO, None))
        self.assertEqual(item.fallback, ["https://x.test/v.mp4"])
        self.assertIsNone(sources.gallery_item("text:hello", {}))
        titled = sources.gallery_item(
            "https://x.test/a.jpg", {"content": "Four more years. http://t.co/x"}
        )
        self.assertEqual(titled.title, "Four more years.")

    def test_ytdl_info_collects_heights_and_audio(self):
        result = sources.ytdl_result({
            "title": "T", "extractor": "youtube", "duration": 8, "formats": [
                {"vcodec": "none", "acodec": "opus", "filesize": 100},
                {"vcodec": "avc1", "acodec": "none", "height": 720, "width": 1280,
                 "filesize": 1000},
            ],
        })
        item = result.items[0]
        self.assertEqual((item.heights, item.widths, item.has_audio),
                         ({720: 1100}, {720: 1280}, True))

    def test_heights_ignore_gif_renditions(self):
        result = sources.ytdl_result({"title": "T", "extractor": "imgur", "formats": IMGUR_FORMATS})
        self.assertEqual(result.items[0].heights, {})

    def test_formats_without_height_can_be_selected(self):
        info = {"id": "x", "title": "T", "extractor": "imgur", "extractor_key": "Imgur",
                "webpage_url": "https://imgur.com/x", "formats": IMGUR_FORMATS}
        for quality in ("best", "720"):
            for fallback in (False, True):
                options = DownloadOptions(urls=[], output_dir=Path("."), video_quality=quality)
                selector = core.build_ydl_opts(options, fallback=fallback)["format"]
                with self.subTest(selector=selector):
                    with yt_dlp.YoutubeDL({"quiet": True, "format": selector}) as ydl:
                        chosen = ydl.process_video_result(copy.deepcopy(info), download=False)
                    self.assertEqual(chosen["format_id"], "mp4")

    def test_ytdl_flat_entries_are_a_playlist(self):
        result = sources.ytdl_result(
            {"entries": [{"_type": "url", "title": "a"}, {"_type": "url", "title": "b"}]}
        )
        self.assertTrue(result.is_playlist)
        self.assertEqual(result.count, 2)

    def test_long_playlists_report_their_real_size(self):
        entries = [{"_type": "url", "title": str(n)} for n in range(sources.PLAYLIST_LIMIT)]
        declared = merge_probes(
            sources.ytdl_result({"entries": entries, "playlist_count": 950}), None, None
        )
        self.assertEqual(declared.recommended.detail, "950 elementos")
        unknown = merge_probes(sources.ytdl_result({"entries": entries}), None, None)
        self.assertEqual(unknown.recommended.detail, "200 elementos o más")


@unittest.skipUnless(shutil.which("ffmpeg"), "ffmpeg is not installed")
class FfmpegTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.folder = Path(cls.temp.name)
        cls.clip = cls.folder / "clip.mp4"
        cls.picture = cls.folder / "picture.png"
        for arguments in (
            ["-f", "lavfi", "-i", "testsrc=size=65x48:rate=10:duration=1", "-f", "lavfi",
             "-i", "sine=duration=1", "-pix_fmt", "yuv444p", str(cls.clip)],
            ["-f", "lavfi", "-i", "color=red@0.0:size=16x16,format=rgba", "-frames:v", "1",
             str(cls.picture)],
        ):
            subprocess.run(["ffmpeg", "-loglevel", "error", "-y", *arguments], check=True)

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def convert(self, source, target, name):
        output = sources.convert_with_ffmpeg(source, target, self.folder / f"{name}.{target}")
        self.assertGreater(output.stat().st_size, 0)
        return output

    def test_video_to_gif_and_back(self):
        gif = self.convert(self.clip, "gif", "anim")
        self.assertEqual(gif.read_bytes()[:3], b"GIF")
        self.convert(gif, "mp4", "back")

    def test_image_conversions_flatten_transparency_to_white(self):
        jpg = self.convert(self.picture, "jpg", "flat")
        pixels = subprocess.run(
            ["ffmpeg", "-loglevel", "error", "-i", str(jpg), "-f", "rawvideo",
             "-pix_fmt", "rgb24", "-"],
            check=True, capture_output=True,
        ).stdout
        self.assertGreater(min(pixels[:3]), 240)
        self.convert(jpg, "png", "again")

    def test_video_to_audio(self):
        for target in ("mp3", "m4a", "opus"):
            self.convert(self.clip, target, "sound")

    def test_unreadable_input_gives_a_readable_error(self):
        broken = self.folder / "broken.mp4"
        broken.write_bytes(b"nope")
        with self.assertRaisesRegex(sources.DownloadFailed, "ffmpeg no pudo"):
            sources.convert_with_ffmpeg(broken, "gif", self.folder / "x.gif")


if __name__ == "__main__":
    unittest.main()
