"""How YouTube is analysed and downloaded when it rejects links or JavaScript is slow."""

import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

import yt_dlp
from yt_dlp.utils import DownloadError

from engine import core, sources
from engine.core import DownloadOptions
from engine.sources import CookieSource
from engine.media import explain_failure

VIDEO = "https://youtu.be/II7TF2WXF2Q"
QUICKJS = {"quickjs": {"path": "/bin/qjs"}}
NODE = {"node": {"path": None}}
FORBIDDEN = DownloadError("ERROR: unable to download video data: HTTP Error 403: Forbidden")
NO_FORMAT = DownloadError("ERROR: [youtube] x: Requested format is not available. Use --list-formats")
AGE = DownloadError("ERROR: [youtube] x: Sign in to confirm your age")
BOT = DownloadError("ERROR: [youtube] x: Sign in to confirm you\u2019re not a bot. Use --cookies-from-browser")
FOUND = {"title": "T", "extractor": "youtube", "formats": [
    {"format_id": "1", "height": 360, "vcodec": "avc1", "acodec": "none", "protocol": "https"}]}


class FakeYtdl:
    """Answers each extraction with the next outcome and remembers the options it received."""

    def __init__(self, *outcomes):
        self.outcomes, self.calls, self.sessions = list(outcomes), [], []

    def __call__(self, opts):
        self.calls.append(opts)
        session = mock.MagicMock()
        session.__enter__.return_value = session
        session.params = opts
        session.prepare_filename.return_value = "x.mp4"
        outcome = self.outcomes.pop(0)
        session.extract_info.side_effect = [outcome]
        session.process_ie_result.side_effect = [outcome]
        session.sanitize_info.side_effect = lambda info, **_: {**info, "epoch": time.time()}
        self.sessions.append(session)
        return session


class YoutubeTest(unittest.TestCase):
    def run_with(self, function, *outcomes, runtimes=QUICKJS, ffmpeg="/bin/ffmpeg"):
        self.fake = fake = FakeYtdl(*outcomes)
        with mock.patch("yt_dlp.YoutubeDL", fake), \
                mock.patch.object(core, "BLOCK_PAUSES", (0, 0)), \
                mock.patch.object(sources, "BLOCK_PAUSES", (0, 0)), \
                mock.patch.object(core, "detect_js_runtimes", return_value=runtimes), \
                mock.patch.object(sources, "detect_js_runtimes", return_value=runtimes), \
                mock.patch.object(core, "detect_ffmpeg", return_value=ffmpeg):
            return function(), fake.calls

    def download(self, *outcomes, url=VIDEO, media_format="mp4", info=None, cookies="secret", **kwargs):
        with tempfile.TemporaryDirectory() as folder:
            options = DownloadOptions(
                urls=[url], output_dir=Path(folder), media_format=media_format,
                video_quality="360", cookies_text=cookies, info=info)
            results, calls = self.run_with(lambda: core.download_media(options), *outcomes, **kwargs)
        return results[0], calls


class HostTests(unittest.TestCase):
    def test_only_real_youtube_hosts_count(self):
        for url in (VIDEO, "youtube.com/shorts/x", "https://m.youtube.com/watch?v=x",
                    "https://music.youtube.com/watch?v=x", "https://www.youtube-nocookie.com/embed/x"):
            self.assertTrue(core.is_youtube(url), url)
        for url in ("https://notyoutube.com/x", "https://youtube.com.evil.test/x",
                    "https://instagram.com/youtube.com", "https://x.test/?u=youtu.be"):
            self.assertFalse(core.is_youtube(url), url)


class DownloadTests(YoutubeTest):
    def test_phone_starts_without_javascript_or_session(self):
        result, calls = self.download(FOUND)
        self.assertTrue(result.success)
        self.assertEqual(len(calls), 1)
        self.assertEqual((calls[0]["js_runtimes"], calls[0]["check_formats"]), ({}, "selected"))
        self.assertNotIn("cookiefile", calls[0])

    def test_rejected_link_is_retried_with_fragments_at_the_same_quality(self):
        result, calls = self.download(FORBIDDEN, FOUND)
        self.assertTrue(result.success)
        self.assertEqual(calls[1]["format"], "bestvideo[height<=360][protocol^=m3u8]"
                         "+bestaudio[protocol^=m3u8]/best[height<=?360][protocol^=m3u8]")

    def test_every_file_stays_in_the_chosen_folder(self):
        # yt-dlp writes the files that test a format in its "temp" path.
        options = DownloadOptions(urls=[VIDEO], output_dir=Path("/downloads").absolute())
        with yt_dlp.YoutubeDL({**core.build_ydl_opts(options), "quiet": True}) as ydl:
            self.assertEqual(Path(ydl.get_output_path("temp")), options.output_dir)
            name = ydl.prepare_filename({"title": "T", "ext": "mp4", "id": "x"})
            self.assertEqual(Path(name), options.output_dir / "T.mp4")

    def test_audio_is_retried_too(self):
        result, calls = self.download(FORBIDDEN, FOUND, media_format="mp3")
        self.assertTrue(result.success)
        self.assertEqual(calls[1]["format"], "bestaudio[protocol^=m3u8]/best[protocol^=m3u8]")

    def test_restricted_video_ends_with_javascript_and_session(self):
        result, calls = self.download(AGE, AGE, FOUND)
        self.assertTrue(result.success)
        self.assertEqual(calls[2]["js_runtimes"], QUICKJS)
        self.assertIn("cookiefile", calls[2])

    def test_error_names_the_cause_and_not_the_missing_format(self):
        for outcomes in ((FORBIDDEN, NO_FORMAT, NO_FORMAT), (NO_FORMAT, NO_FORMAT, NO_FORMAT)):
            result, _ = self.download(*outcomes)
            self.assertFalse(result.success)
            self.assertIn("YouTube rechazó la descarga", result.error)
        self.assertIn("confirm your age", self.download(AGE, AGE, AGE)[0].error)

    def test_fast_runtime_keeps_the_session_from_the_start(self):
        result, calls = self.download(FORBIDDEN, FOUND, runtimes=NODE)
        self.assertTrue(result.success)
        self.assertTrue(all(c["js_runtimes"] == NODE and "cookiefile" in c for c in calls))

    def test_without_ffmpeg_the_last_attempt_does_not_merge(self):
        _, calls = self.download(NO_FORMAT, NO_FORMAT, FOUND, runtimes=NODE, ffmpeg=None)
        self.assertEqual(calls[2]["format"], "best[height<=?360]")

    def test_other_sites_are_untouched(self):
        result, calls = self.download(FORBIDDEN, FORBIDDEN, url="https://instagram.com/reel/x")
        self.assertIn("403", result.error)
        self.assertEqual([c["format"] for c in calls],
                         ["bestvideo[height<=360]+bestaudio/best[height<=?360]", "best[height<=?360]"])
        self.assertNotIn("check_formats", calls[0])
        self.assertEqual(calls[0]["js_runtimes"], QUICKJS)


class AnalysisTests(YoutubeTest):
    def probe(self, *outcomes, url=VIDEO, **kwargs):
        return self.run_with(lambda: sources.probe_ytdl(url, CookieSource(), False), *outcomes, **kwargs)

    def test_public_video_needs_no_javascript(self):
        result, calls = self.probe(FOUND)
        self.assertEqual((len(result.items), len(calls), calls[0]["js_runtimes"]), (1, 1, {}))

    def test_javascript_is_used_when_nothing_was_found(self):
        for first in (AGE, {"title": "T", "extractor": "youtube", "formats": []}):
            result, calls = self.probe(first, FOUND)
            self.assertEqual((len(result.items), calls[1]["js_runtimes"]), (1, QUICKJS))

    def test_other_sites_are_analysed_once(self):
        result, calls = self.probe(AGE, url="https://instagram.com/reel/x")
        self.assertEqual((len(calls), calls[0]["js_runtimes"]), (1, QUICKJS))
        self.assertIn("confirm your age", result.error)


class BlockedNetworkTests(YoutubeTest):
    def probe(self, *outcomes, cookies=CookieSource()):
        return self.run_with(lambda: sources.probe_ytdl(VIDEO, cookies, False), *outcomes)

    def test_download_uses_the_analysis_without_asking_again(self):
        info = self.probe(FOUND)[0].info
        result, calls = self.download(FOUND, info=info)
        self.assertEqual((result.success, len(calls)), (True, 1))
        self.fake.sessions[0].extract_info.assert_not_called()

    def test_rejected_links_of_the_analysis_end_in_a_new_request(self):
        result, calls = self.download(FORBIDDEN, NO_FORMAT, FOUND, info={**FOUND, "epoch": time.time()})
        self.assertTrue(result.success)
        self.assertIn("m3u8", calls[1]["format"])
        self.assertEqual([s.extract_info.called for s in self.fake.sessions], [False, False, True])

    def test_old_analysis_is_not_used(self):
        self.download(FOUND, info={**FOUND, "epoch": time.time() - core.ANALYSIS_LIFE - 1})
        self.fake.sessions[0].extract_info.assert_called_once()

    def test_blocked_request_is_repeated(self):
        result, calls = self.probe(BOT, BOT, FOUND)
        self.assertEqual((len(result.items), [c["js_runtimes"] for c in calls]), (1, [{}] * 3))
        result, calls = self.download(BOT, BOT, FOUND, cookies=None)
        self.assertEqual((result.success, len({c["format"] for c in calls})), (True, 1))

    def test_block_that_lasts_ends_with_the_full_method(self):
        result, calls = self.probe(BOT, BOT, BOT, BOT)
        self.assertEqual([c["js_runtimes"] for c in calls], [{}, {}, {}, QUICKJS])
        result, calls = self.download(BOT, BOT, BOT, BOT, cookies=None)
        self.assertEqual([c["js_runtimes"] for c in calls], [{}, {}, {}, QUICKJS])
        self.assertIn("not a bot", result.error)

    def test_cancelled_analysis_does_not_ask_again(self):
        cancelled, notices = threading.Event(), []

        def log(level, message):  # the user cancels while it waits
            notices.append(message)
            cancelled.set()

        result, calls = self.run_with(
            lambda: sources.probe_ytdl(VIDEO, CookieSource(), False, log, cancelled), BOT, FOUND)
        self.assertEqual((len(result.items), len(calls), len(notices)), (0, 1, 1))

    def test_session_is_used_without_waiting(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, "cookies.txt")
            path.write_text("# Netscape HTTP Cookie File\n", encoding="utf-8")
            result, calls = self.probe(BOT, FOUND, cookies=CookieSource("file", str(path)))
        self.assertEqual(len(result.items), 1)
        self.assertEqual(["cookiefile" in c for c in calls], [False, True])
        result, calls = self.download(BOT, FOUND)
        self.assertEqual((result.success, ["cookiefile" in c for c in calls]), (True, [False, True]))

    def test_broken_ffmpeg_is_explained_at_once(self):
        result, calls = self.download(DownloadError("ERROR: ... but ffmpeg is not installed. Aborting"))
        self.assertEqual(len(calls), 1)
        self.assertIn("ffmpeg no funciona", result.error)

    def test_error_tells_a_blocked_network_from_a_restricted_video(self):
        blocked, restricted = explain_failure([str(BOT)]), explain_failure([str(AGE)])
        self.assertEqual((blocked.needs_login, blocked.blocked), (True, True))
        self.assertEqual((restricted.needs_login, restricted.blocked), (True, False))
        self.assertIn("otra red", str(blocked))
        self.assertEqual(blocked.causes, [str(BOT)])


if __name__ == "__main__":
    unittest.main()
