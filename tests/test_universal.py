import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from engine import core, universal
from engine.core import DownloadResult
from engine.sources import CookieSource, DownloadFailed
from engine.media import AnalysisError, MediaAnalysis, MediaItem, MediaKind, build_choices


def analysis_of(items, title="Post", engine="gallery", **kwargs):
    return MediaAnalysis(
        url="https://x.test/p", site="X", title=title, engine=engine, items=items,
        choices=build_choices(items, **kwargs), is_playlist=kwargs.get("is_playlist", False),
    )


def picture(name):
    return MediaItem(MediaKind.IMAGE, title=name, ext="jpg", url=f"https://x.test/{name}.jpg")


def fake_download(item, folder, progress=None, cancel=None, stem="file"):
    if "broken" in item.url:
        raise DownloadFailed("HTTP 500")
    target = Path(folder) / f"{stem}.jpg"
    target.write_bytes(b"data")
    return target


class TempDirTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)

    def names(self):
        return sorted(p.relative_to(self.folder).as_posix() for p in self.folder.rglob("*"))


class UrlTests(unittest.TestCase):
    def test_scheme_is_added_and_spaces_stripped(self):
        self.assertEqual(universal.normalize_url("  youtu.be/abc "), "https://youtu.be/abc")
        self.assertEqual(universal.normalize_url("http://x.test/a"), "http://x.test/a")

    def test_other_schemes_and_junk_are_rejected(self):
        for text in ("", "file:///c:/a", "javascript:alert(1)", "ftp://x.test/a", "hola",
                     "two words.com"):
            with self.assertRaises(AnalysisError, msg=text):
                universal.normalize_url(text)


class NameTests(TempDirTest):
    def test_names_are_safe_on_windows(self):
        self.assertEqual(universal.safe_name('a<b>:"c?.jpg'), "a_b___c_.jpg")
        self.assertEqual(universal.safe_name("CON.txt"), "_CON.txt")
        self.assertEqual(universal.safe_name("name. . "), "name")
        self.assertEqual(universal.safe_name("..."), "descarga")
        long = universal.safe_name("a" * 300 + ".mp4")
        self.assertEqual((len(long), long[-4:]), (120, ".mp4"))

    def test_existing_files_are_never_overwritten(self):
        (self.folder / "a.jpg").write_text("old")
        source = self.folder / "src"
        source.write_text("new")
        moved = universal.move_unique(source, self.folder, "a.jpg")
        self.assertEqual(moved.name, "a (2).jpg")
        self.assertEqual((self.folder / "a.jpg").read_text(), "old")


class DownloadTests(TempDirTest):
    def setUp(self):
        super().setUp()
        patcher = mock.patch("engine.sources.download_file", side_effect=fake_download)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_single_item_lands_in_the_folder_without_staging_leftovers(self):
        analysis = analysis_of([picture("one")])
        first = universal.download_choice(analysis, analysis.recommended, self.folder)
        second = universal.download_choice(analysis, analysis.recommended, self.folder)
        self.assertTrue(first.success and second.success)
        self.assertEqual(self.names(), ["one (2).jpg", "one.jpg"])
        self.assertEqual(Path(second.filepath).name, "one (2).jpg")

    def test_gallery_goes_into_a_subfolder(self):
        analysis = analysis_of([picture("a"), picture("b")])
        result = universal.download_choice(analysis, analysis.recommended, self.folder)
        self.assertTrue(result.success)
        self.assertEqual(self.names(), ["Post", "Post/Post - 01.jpg", "Post/Post - 02.jpg"])
        self.assertEqual(len(result.filepaths), 2)

    def test_partial_gallery_keeps_what_succeeded(self):
        analysis = analysis_of([picture("a"), picture("broken")])
        result = universal.download_choice(analysis, analysis.recommended, self.folder)
        self.assertFalse(result.success)
        self.assertIn("Fallaron 1 de 2", result.error)
        self.assertEqual(self.names(), ["Post", "Post/Post - 01.jpg"])

    def test_failure_and_cancel_leave_nothing_behind(self):
        broken = analysis_of([picture("broken")])
        self.assertFalse(
            universal.download_choice(broken, broken.recommended, self.folder).success
        )
        event = threading.Event()
        event.set()
        fine = analysis_of([picture("a")])
        result = universal.download_choice(
            fine, fine.recommended, self.folder, cancel_event=event
        )
        self.assertFalse(result.success)
        self.assertEqual(self.names(), [])

    def test_only_its_own_staging_folder_is_removed(self):
        other = self.folder / ".ytdl-other"
        other.mkdir()
        analysis = analysis_of([picture("a")])
        universal.download_choice(analysis, analysis.recommended, self.folder)
        self.assertTrue(other.is_dir())


class YtdlTests(TempDirTest):
    def run_fake(self, analysis, choice_id, files, success=True, options=None):
        calls = []

        def fake_media(opts, **kwargs):
            calls.append(opts)
            for name in files:
                (opts.output_dir / name).write_bytes(b"x")
            return [DownloadResult(url=opts.urls[0], success=success, error="boom")]

        with mock.patch("engine.universal.download_media", side_effect=fake_media):
            result = universal.download_choice(
                analysis, analysis.choice(choice_id), self.folder, options
            )
        return result, calls[0]

    def video(self, **kwargs):
        return MediaItem(MediaKind.VIDEO, engine="ytdl", heights={1920: None}, **kwargs)

    def test_vertical_video_uses_core_with_its_height(self):
        analysis = analysis_of([self.video()], engine="ytdl")
        result, opts = self.run_fake(
            analysis, "video-1920", ["Clip.mp4", "Clip.es.vtt"],
            options=universal.UniversalOptions(video_format="mkv", download_subtitles=True),
        )
        self.assertTrue(result.success)
        self.assertEqual(Path(result.filepath).name, "Clip.mp4")
        self.assertEqual((opts.video_quality, opts.media_format, opts.download_subtitles),
                         ("1920", "mkv", True))
        self.assertIn("[height<=1920]", core.build_ydl_opts(opts)["format"])
        self.assertEqual(self.names(), ["Clip.es.vtt", "Clip.mp4"])

    def test_dotted_titles_are_not_mistaken_for_partial_streams(self):
        analysis = analysis_of([self.video()], engine="ytdl")
        self.run_fake(analysis, "video-1920", ["My.favorite.mp4", "a.f137.mp4"])
        self.assertEqual(self.names(), ["My.favorite.mp4"])

    def test_subtitles_follow_a_renamed_video(self):
        (self.folder / "Clip.mp4").write_text("old")
        analysis = analysis_of([self.video()], engine="ytdl")
        self.run_fake(analysis, "video-1920", ["Clip.mp4", "Clip.es.vtt"])
        self.assertEqual(self.names(), ["Clip (2).es.vtt", "Clip (2).mp4", "Clip.mp4"])

    def test_entry_of_a_multi_video_post_selects_its_playlist_item(self):
        items = [self.video(playlist_index=1), self.video(playlist_index=2)]
        analysis = analysis_of(items, engine="ytdl")
        _, opts = self.run_fake(analysis, "item-2-original", ["b.mp4"])
        self.assertEqual((opts.playlist_items, opts.allow_playlist), ("2", True))

    def test_failed_playlist_keeps_completed_videos_only(self):
        items = [self.video(), self.video()]
        analysis = analysis_of(items, engine="ytdl", is_playlist=True, count=2)
        result, opts = self.run_fake(
            analysis, "all-720", ["001 - a.mp4", "002 - b.f137.mp4", "002 - b.mp4.part"],
            success=False,
        )
        self.assertFalse(result.success)
        self.assertEqual(self.names(), ["001 - a.mp4"])
        self.assertIn("playlist_index", opts.filename_template)

    def test_cookies_file_is_passed_as_a_copy(self):
        cookies = self.folder / "cookies.txt"
        cookies.write_text("# Netscape HTTP Cookie File\n")
        options = core.DownloadOptions(["u"], self.folder, cookies_text=cookies.read_text())
        first = core.build_ydl_opts(options)["cookiefile"]
        self.assertIsNot(first, core.build_ydl_opts(options)["cookiefile"])
        self.assertEqual(CookieSource("file", str(cookies)).read_text(), first.getvalue())


class PickTests(unittest.TestCase):
    def test_quality_and_format_requests(self):
        clip = analysis_of(
            [MediaItem(MediaKind.VIDEO, engine="ytdl", heights={1080: None, 480: None})]
        )
        self.assertEqual(universal.pick_choice(clip, quality="720").id, "video-480")
        self.assertEqual(universal.pick_choice(clip, quality="240").id, "video-480")
        self.assertEqual(universal.pick_choice(clip, "gif").id, "gif")
        photo = analysis_of([picture("a")])
        self.assertEqual(universal.pick_choice(photo, "jpg").id, "image-original")
        self.assertEqual(universal.pick_choice(photo, "png").id, "image-png")
        with self.assertRaises(AnalysisError):
            universal.pick_choice(photo, "gif")


if __name__ == "__main__":
    unittest.main()
