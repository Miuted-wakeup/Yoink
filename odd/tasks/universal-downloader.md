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
| `engine/options.py` | What can be asked for; light, so a program can prepare a request without the extractors |
| `desktop/cli.py`, `desktop/gui.py` | Entry points |
| `desktop/service.py` | Engine in a process of its own for the window, alive only while it is useful |
| `desktop/screen.py` | Pictures that paint themselves: the artwork and everything that moves |
| `desktop/build.spec` | One folder with the window, the terminal tool and their shared libraries |

## Tasks

- [x] T1 Domain, engines and use cases with unit tests (delegated: writer trigger, 2+ non-trivial files)
- [x] T2 CLI and interactive console (delegated)
- [x] T3 GUI: analyze and choose from the options list (delegated)
- [x] T4 Dependencies, build script, README (delegated)
- [x] T5 Real-link verification by the parent (inline)
- [x] T6 Performance of the desktop program (user request, 2026-12-24): opening time, processor at rest, memory and disk, with the same look and functions (inline)
- [x] T7 Named Yoink by Muted: new licence, settings kept from the old name, and a missing ffmpeg explained at once (inline)

## Acceptance criteria

- An image post, a multi-image post, a GIF and a video each list correct options and download a valid file.
- YouTube behavior and existing flags do not regress.
- A login-protected link produces a clear explanation instead of a stack trace.

## Checks

- TDD mode: not configured in project or session, so ordinary functional checks apply. Runner: `.venv\Scripts\python.exe -m unittest discover -s tests -t .`
- Receipt-driven development: off (global), so no native review.
- Delivery: straight to `main`, without pull requests (`exception-ok`).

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

## Performance of the desktop program (T6, 2026-12-24)

Measured from outside with the built programs, i5-12450H, range of the six editions:

| | Before | Now |
|---|---|---|
| Until the window is drawn | 4.2 s (Rias) | 0.40 to 0.68 s |
| Processor used to open | 3.6 s | 0.36 to 0.45 s |
| Written to disk at each opening | 57 MB | 0 |
| Processor at rest, window in sight | 3.3 to 5.4 % of a core | 0.00 % |
| Processor with the characters moving | 4.2 to 7.0 % | 1.1 to 1.8 % |
| Private memory | 68 to 88 MB | 24 to 27 MB |
| Processes | 2 | 1 |
| Size of both programs | 65 MB | 51 MB |
| Start of `ytdl.exe` | 3.5 s | 0.4 s |

- While there is work the engine adds a process of about 60 MB, which ends 60 s after the last job. The most seen for everything together (window, engine and conversions) was 130 MB.
- The characters rest 11 s after the last touch and move again with the pointer or the keyboard. With the pointer still over the window Tk looks at it four times a second (about 0.07 %).
- The look was compared in 30 pictures (five states of each edition): differences of 1 to 5 levels of 255, and 16 at most in the glow of the circle of Rias.
- The built program was used from start to end with local links (video, picture, page, two links, cancelling an analysis and a download, console commands, closing during a download) and with one public YouTube video: no errors, other windows, processes or temporary files left behind.
- `tools/mobile_assets.py` was adapted to `lain-glitch.mjpeg`; the exported art was compared, not replaced.
- Not run: the unit tests (not asked for). The Android app uses the same `engine/` and was not rebuilt.

## Yoink 1.5 (T7, 2026-12-24)

- Without ffmpeg, a YouTube video failed after 49 s with an error of yt-dlp in English. Now the links already found are tried without merging and the answer comes in 9.5 s, with the command that installs ffmpeg.
- Node is not needed: with public videos the options and the MP3 were the same without it.
- Built program: opened in Rias and Lain, and in Maka with the settings of the old name; a YouTube video and a GIF downloaded. Not run: the unit tests (not asked for).

## Not verified

- Cookies (file or Firefox): the user's session was not used.
- Playlist download with real links.
- Facebook videos: the only link tried failed (`Cannot parse data` in yt-dlp).

## Decision

- `curl_cffi` was tried in an isolated environment and not added: it offers higher TikTok resolutions (1024 instead of 960 px high), but works by imitating a browser fingerprint to get past bot detection.

## Next step

- None pending on the desktop.
