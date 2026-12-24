# Universal downloader

## Objective

Paste a link from any social network (video, image, GIF, gallery) and get the list of download options that actually exist for that link.

## Problem and why

The tool only uses `yt-dlp`, which extracts video/audio. Measured on 2026-12-22 with public links and no cookies, `yt-dlp` fails on image posts from X, Pinterest, TikTok, Imgur and Facebook, all of which `gallery-dl` 1.32.23 resolves. `yt-dlp` in turn resolves YouTube and Instagram videos that `gallery-dl` cannot. Giphy and Tenor expose the real GIF through OpenGraph tags only.

## Scope

- Analyze a link with `yt-dlp` and `gallery-dl`, then OpenGraph metadata as a fallback.
- Offer concrete options: video per available resolution, audio formats, GIF, original image, JPG/PNG conversion, whole gallery or a single item, thumbnail.
- GUI, CLI and interactive console all use the same analysis.
- Optional cookies (off by default): `cookies.txt` file or Firefox profile, only when the user selects it.

Out of scope: DRM content, bypassing logins, whole-profile mirroring.

## Constraints

- Existing CLI flags and the public API of `engine/core.py` keep working (automations depend on them).
- UI copy stays in Spanish, as in the existing project. Code and commits in English.
- No collisions: two downloads with the same title must never overwrite or silently skip each other.

## Architecture

| Module | Responsibility |
|---|---|
| `engine/core.py` | `yt-dlp` engine (existing) |
| `engine/media.py` | Pure domain: `MediaItem`, `DownloadChoice`, `MediaAnalysis`, option building, merge rules |
| `engine/sources.py` | Adapters: `yt-dlp` probe, `gallery-dl` probe, OpenGraph probe, HTTP download, ffmpeg conversion |
| `engine/universal.py` | Use cases: `analyze_url`, `download_choice` (staging folder, unique final names) |
| `desktop/cli.py`, `desktop/gui.py` | Entry points |

## Tasks

- [x] T1 Domain, engines and use cases with unit tests (delegated: writer trigger, 2+ non-trivial files)
- [x] T2 CLI and interactive console (delegated)
- [x] T3 GUI: analyze and choose from the options list (delegated)
- [x] T4 Dependencies, build script, README (delegated)
- [x] T5 Real-link verification by the parent (inline)

## Acceptance criteria

- An image post, a multi-image post, a GIF and a video each list correct options and download a valid file.
- YouTube behavior and existing flags do not regress.
- A login-protected link produces a clear explanation instead of a stack trace.

## Checks

- TDD mode: not configured in project or session, so ordinary functional checks apply. Runner: `.venv\Scripts\python.exe -m unittest discover -s tests -t .`
- Receipt-driven development: off (global), so no native review.
- Delivery: local repository without remote; no pull request planned (`exception-ok`).

## Progress

- Baseline imported into Git on `main`; work happens on `feat/universal-downloader`.
- T1: d3bfc63, 9cfaca4, 181ee33. T2: 74e17a3. T3: 5a39e26. T4: 1f45ec3, 3cd0848, 212f1e7.
- T5 found and fixed in 22dde2b: Imgur MP4 without a declared height was not selectable, TikTok audio was mislabeled as MP3, long playlists reported 200 items. GUI: the options list was cramped and the progress bar stayed full after an analysis.

## Verification evidence (2026-12-22)

- Unit tests: 66 pass.
- Real downloads validated with ffprobe: YouTube (video, MP3), X photo, TikTok photo post (17 files), Pinterest (photo, video), Imgur, Facebook photo, Instagram video, Tenor GIF, direct GIF. A YouTube playlist was listed, not downloaded.
- Videos from X: 3 of 3, including a mixed photo and video post. TikTok videos: 2 of 4; the other two are reported by TikTok as blocked for this IP address.
- GUI driven with real links: 3 of 3 downloads, no Tk errors, no overwrites.
- Login-protected links (Instagram photo, Reddit) show a clear explanation.

## Not verified

- Cookies (file or Firefox): the user's session was not used.
- Playlist download with real links.
- Facebook videos: the only link tried failed (`Cannot parse data` in yt-dlp).

## Decision

- `curl_cffi` was tried in an isolated environment and not added: it offers higher TikTok resolutions (1024 instead of 960 px high), but works by imitating a browser fingerprint to get past bot detection.

## Next step

- Merged into `main` on the user's request. No pending tasks.
