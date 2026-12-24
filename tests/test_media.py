import unittest

from engine.media import (
    AnalysisError,
    MediaItem,
    MediaKind,
    ProbeResult,
    build_choices,
    classify_kind,
    clean_message,
    explain_failure,
    merge_probes,
)


def video(**kwargs):
    values = {"engine": "ytdl", "title": "Clip", "ext": "mp4", "has_audio": True}
    values.update(kwargs)
    return MediaItem(MediaKind.VIDEO, **values)


def image(ext="jpg", **kwargs):
    return MediaItem(MediaKind.IMAGE, ext=ext, url=f"https://x.test/a.{ext}", **kwargs)


def ids(choices):
    return [c.id for c in choices]


class ChoiceTests(unittest.TestCase):
    def assert_one_recommended(self, choices, expected):
        self.assertEqual([c.id for c in choices if c.recommended], [expected])

    def test_single_video_lists_real_heights_highest_first(self):
        choices = build_choices(
            [video(heights={360: None, 1080: 5 * 1024**2}, widths={1080: 1920}, duration=20,
                   thumbnail="https://x.test/t.jpg")]
        )
        self.assertEqual(ids(choices)[:2], ["video-1080", "video-360"])
        self.assertEqual(choices[0].label, "Video MP4 · 1080p")
        self.assertIn("1920x1080", choices[0].detail)
        self.assertIn("5.0 MB", choices[0].detail)
        self.assertIn("audio-mp3", ids(choices))
        self.assertIn("gif", ids(choices))
        self.assertIn("thumbnail", ids(choices))
        self.assert_one_recommended(choices, "video-1080")

    def test_silent_long_video_offers_neither_audio_nor_gif(self):
        choices = build_choices([video(has_audio=False, duration=600)])
        self.assertEqual(ids(choices), ["video-best"])

    def test_unknown_audio_is_treated_as_possible(self):
        self.assertIn("audio-mp3", ids(build_choices([video(has_audio=None)])))

    def test_vertical_video_keeps_its_height_as_quality(self):
        choices = build_choices([video(heights={1920: None, 640: None}, widths={1920: 1080})])
        self.assertEqual((choices[0].id, choices[0].quality), ("video-1920", "1920"))
        self.assertIn("1080x1920", choices[0].detail)

    def test_single_image_offers_original_and_other_formats(self):
        self.assertEqual(ids(build_choices([image("webp")])),
                         ["image-original", "image-jpg", "image-png"])
        self.assertEqual(ids(build_choices([image("jpg")])), ["image-original", "image-png"])

    def test_gallery_offers_everything_and_each_item(self):
        choices = build_choices([image(), image("png")])
        self.assertEqual(
            ids(choices),
            ["all-original", "all-jpg", "all-png", "item-1-original", "item-2-original"],
        )
        self.assertIn("2 archivos", choices[0].label)
        self.assert_one_recommended(choices, "all-original")

    def test_mixed_gallery_converts_only_the_images(self):
        clip = MediaItem(MediaKind.VIDEO, ext="mp4", url="https://x.test/v.mp4")
        choices = {c.id: c for c in build_choices([clip, image()])}
        self.assertEqual(choices["all-original"].items, (0, 1))
        self.assertEqual(choices["all-jpg"].items, (1,))

    def test_real_gif_offers_gif_and_mp4(self):
        choices = build_choices([MediaItem(MediaKind.GIF, ext="gif")])
        self.assertEqual([(c.id, c.target) for c in choices],
                         [("gif", "original"), ("video-best", "mp4")])
        self.assert_one_recommended(choices, "gif")

    def test_animated_gif_mp4_recommends_converting_to_gif(self):
        choices = build_choices([MediaItem(MediaKind.GIF, ext="mp4")])
        self.assertEqual([(c.id, c.target) for c in choices],
                         [("gif", "gif"), ("video-best", "original")])
        self.assert_one_recommended(choices, "gif")

    def test_playlist_offers_whole_list_options(self):
        items = [video(), video()]
        choices = build_choices(items, is_playlist=True, count=2)
        self.assertEqual(ids(choices),
                         ["all-best", "all-1080", "all-720", "all-mp3", "all-m4a"])
        self.assert_one_recommended(choices, "all-best")

    def test_video_over_a_minute_has_no_gif(self):
        self.assertNotIn("gif", ids(build_choices([video(duration=61)])))


class MergeTests(unittest.TestCase):
    def test_gallery_images_win_over_ytdl_video(self):
        gallery = ProbeResult("gallery", [image(), video(engine="direct")], site="Instagram")
        result = merge_probes(ProbeResult("ytdl", [video()]), gallery, None)
        self.assertEqual(result.engine, "gallery")
        self.assertEqual(len(result.items), 2)

    def test_ytdl_wins_over_gallery_video(self):
        ytdl = ProbeResult("ytdl", [video(heights={720: None})], extractor="twitter")
        gallery = ProbeResult("gallery", [video(engine="direct")])
        self.assertEqual(merge_probes(ytdl, gallery, None).engine, "ytdl")

    def test_generic_page_with_gif_recommends_the_gif(self):
        ytdl = ProbeResult("ytdl", [video(has_audio=None)], extractor="generic")
        gif = MediaItem(MediaKind.GIF, ext="gif", url="https://x.test/a.gif")
        result = merge_probes(ytdl, ProbeResult("gallery"), ProbeResult("opengraph", [gif]),
                              url="https://www.giphy.test/g")
        self.assertEqual([c.id for c in result.choices], ["gif", "video-best"])
        self.assertEqual(result.items[result.choice("video-best").items[0]].engine, "ytdl")
        self.assertEqual(result.recommended.id, "gif")
        self.assertEqual(result.site, "giphy.test")

    def test_generic_page_with_preview_image_still_recommends_the_video(self):
        ytdl = ProbeResult("ytdl", [video()], extractor="generic")
        og = ProbeResult("opengraph", [image()])
        result = merge_probes(ytdl, None, og)
        self.assertEqual(result.recommended.id, "video-best")
        self.assertIn("image-original", [c.id for c in result.choices])

    def test_falls_back_to_gallery_then_opengraph(self):
        failed = ProbeResult("ytdl", error="DownloadError: nope")
        gallery = ProbeResult("gallery", [video(engine="direct")])
        self.assertEqual(merge_probes(failed, gallery, None).engine, "gallery")
        og = ProbeResult("opengraph", [image()])
        self.assertEqual(merge_probes(failed, ProbeResult("gallery"), og).engine, "opengraph")

    def test_login_wall_preview_image_is_not_offered(self):
        gallery = ProbeResult("gallery", error="HttpError 401: Unauthorized")
        with self.assertRaises(AnalysisError) as caught:
            merge_probes(None, gallery, ProbeResult("opengraph", [image()]))
        self.assertTrue(caught.exception.needs_login)

    def test_nothing_found_raises(self):
        with self.assertRaises(AnalysisError):
            merge_probes(ProbeResult("ytdl", error="Unsupported URL"), None, None)


class ErrorTests(unittest.TestCase):
    def test_login_errors_are_recognized(self):
        for text in (
            "HttpError 401: Unauthorized",
            "AbortExtraction: You've been blocked by network security.",
            "DownloadError: This video is private",
            "AuthRequired: authenticated cookies needed",
            "DownloadError: Use --cookies-from-browser for the authentication",
        ):
            self.assertTrue(explain_failure([text]).needs_login, text)

    def test_missing_and_unreachable_content(self):
        missing = explain_failure(["HttpError 404: Not Found"])
        self.assertFalse(missing.needs_login)
        self.assertIn("no existe", str(missing))
        self.assertIn("conectar", str(explain_failure(["URLError: getaddrinfo failed"])))

    def test_bug_report_boilerplate_is_removed(self):
        text = clean_message("ERROR: boom; please report this issue on https://github.com/x")
        self.assertEqual(text, "ERROR: boom")

    def test_kind_classification(self):
        self.assertIs(classify_kind("mp4", "animated_gif"), MediaKind.GIF)
        self.assertIs(classify_kind("jpg", "photo"), MediaKind.IMAGE)
        self.assertIs(classify_kind("", "video"), MediaKind.VIDEO)
        self.assertIsNone(classify_kind("zip"))


if __name__ == "__main__":
    unittest.main()
