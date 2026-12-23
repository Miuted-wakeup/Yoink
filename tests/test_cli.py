import contextlib
import io
import json
import unittest
from unittest import mock

import downloader
from core import DownloadResult
from media import AnalysisError, MediaAnalysis, MediaItem, MediaKind, build_choices


def photo_analysis():
    items = [MediaItem(MediaKind.IMAGE, ext="jpg", url="https://x.test/a.jpg")]
    return MediaAnalysis("https://x.test/p", "X", "Post", "gallery", items, build_choices(items))


def run(argv):
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
        code = downloader.main(argv)
    return code, out.getvalue()


def succeed(analysis, choice, *args, **kwargs):
    return DownloadResult(analysis.url, True, filepaths=[choice.id])


class ParserTests(unittest.TestCase):
    def test_existing_flags_keep_their_meaning(self):
        args = downloader.build_parser().parse_args(
            ["u", "-f", "mp3", "-q", "1080", "--audio-quality", "256", "-o", "d", "--playlist",
             "--embed-metadata", "--embed-thumbnail", "--subtitles", "--sub-lang", "en",
             "--template", "%(id)s.%(ext)s", "--json"]
        )
        self.assertEqual((args.media_format, args.video_quality, args.audio_quality),
                         ("mp3", "1080", "256"))

    def test_quality_accepts_any_positive_height(self):
        parser = downloader.build_parser()
        self.assertEqual(parser.parse_args(["u", "-q", "1920"]).video_quality, "1920")
        for bad in ("0", "-5", "high"):
            with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
                parser.parse_args(["u", f"--quality={bad}"])

    def test_selection_text(self):
        self.assertEqual(downloader._parse_selection("1, 3-4", 5), [0, 2, 3])
        self.assertIsNone(downloader._parse_selection("6", 5))
        self.assertIsNone(downloader._parse_selection("a", 5))


class RoutingTests(unittest.TestCase):
    def test_explicit_video_format_keeps_the_direct_path(self):
        done = [DownloadResult("u", True)]
        with mock.patch("downloader.download_media", return_value=done) as direct, \
                mock.patch("downloader.analyze_url") as analyze:
            code, out = run(["u", "-f", "mp4", "--json"])
        self.assertEqual(code, 0)
        self.assertEqual(direct.call_args.args[0].media_format, "mp4")
        self.assertTrue(json.loads(out)["ok"])
        analyze.assert_not_called()

    def test_without_format_downloads_the_recommended_option(self):
        with mock.patch("downloader.analyze_url", return_value=photo_analysis()), \
                mock.patch("downloader.download_choice", side_effect=succeed):
            code, out = run(["x.test/p", "--json"])
        payload = json.loads(out)
        self.assertEqual((code, payload["format"]), (0, "auto"))
        self.assertEqual(payload["results"][0]["filepaths"], ["image-original"])

    def test_options_accept_commas_and_repeats(self):
        with mock.patch("downloader.analyze_url", return_value=photo_analysis()), \
                mock.patch("downloader.download_choice", side_effect=succeed):
            _, out = run(["u", "--option", "image-original,image-png", "--option",
                          "image-png", "--json"])
        self.assertEqual(len(json.loads(out)["results"]), 3)

    def test_unknown_option_is_reported(self):
        with mock.patch("downloader.analyze_url", return_value=photo_analysis()):
            code, out = run(["u", "--option", "nope", "--json"])
        self.assertEqual(code, 1)
        self.assertIn("image-original", json.loads(out)["results"][0]["error"])

    def test_list_reports_choices_and_login_errors_as_json(self):
        answers = [photo_analysis(), AnalysisError("necesita sesión", needs_login=True)]
        with mock.patch("downloader.analyze_url", side_effect=answers):
            code, out = run(["a", "b", "--list", "--json"])
        first, second = json.loads(out)["results"]
        self.assertEqual(code, 1)
        self.assertEqual(first["choices"][0]["id"], "image-original")
        self.assertTrue(second["needs_login"])

    def test_missing_cookies_file_fails_before_any_request(self):
        with mock.patch("downloader.analyze_url") as analyze:
            code, out = run(["u", "--cookies", "no-such-file.txt", "--json"])
        self.assertEqual(code, 2)
        self.assertFalse(json.loads(out)["ok"])
        analyze.assert_not_called()


if __name__ == "__main__":
    unittest.main()
