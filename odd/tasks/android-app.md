# Android app

## Objective
Android version of the universal downloader with the same six editions, plus a share target: share a video or GIF from any app, choose this one, and it is downloaded to the gallery.

## Problem and why
Downloads happen mostly on the phone, where the desktop program is not available.

## Scope
- `android/` Gradle project: Kotlin + Jetpack Compose, minSdk 29, arm64-v8a, sideloaded APK.
- The Python engine (`engine/`) is reused as is through Chaquopy; ffmpeg and QuickJS come from the youtubedl-android packages.
- Decorations are exported from the desktop art by `tools/mobile_assets.py`.

Out of scope: Play Store publication, iOS, transcription.

## Constraints
- UI copy in Spanish; code and comments in English.
- No automated tests, commits, branches or sub-agents unless the user asks for them.
- Browser cookies cannot be read on Android: private content needs a login inside the app or a cookies.txt file.
- Kirby is not used anywhere, on the desktop or on the phone.

## Tasks (all inline; single writer)
- [x] A0 Remove Kirby from the desktop progress bar and rebuild `YTDownloader.exe`
- [x] A1 Gradle project that resolves Chaquopy, yt-dlp, gallery-dl, ffmpeg and QuickJS
- [x] A2 Python bridge: analyze, download, cancel, update of the extractors
- [x] A3 Download service, notifications, gallery publishing, share target
- [x] A4 Exported art and the six editions in portrait, including the Lain console
- [x] A4b Loading screen with an object of the series that fades in and out (about one second)
- [x] A4c Launcher icon and share entry that follow the edition, plus direct shortcuts in the share menu
- [x] A5 Settings: extras, share behaviour, sign-in for private content
- [x] A6 Release APK built (`android/build.ps1` → `dist/Yoink.apk`)
- [ ] A7 Installed and tried on the phone: engine, share menu, icon change, notifications, gallery
- [x] A8 YouTube downloads failed on the phone: cause found, engine corrected, APK 1.1 built
- [x] A8b YouTube download confirmed on the phone (needed A13)
- [x] A9 Riyo sprite redrawn at the level of Rias and Maka, in both programs
- [x] A10 School Days sprite (Kotonoha) redrawn at the same level, in both programs
- [x] A11 The six characters in one pixel-art style (the one of Rias and Maka), in both programs
- [x] A12 YouTube asked for a session that could not be opened in the app: session added, blocked network explained, APK 1.2 built
- [ ] A12b YouTube sign-in confirmed on the phone with a real account
- [x] A13 Real cause of the YouTube failures: ffmpeg never started on Android. Five missing libraries packaged
- [x] A14 Sharing asks for the format and the quality before downloading
- [x] A15 Home screen widget, large and small, whose frame has the textures of each series
- [x] A16 Project split into `engine/`, `desktop/` and `android/`, ready for a repository
- [x] A17 Failed downloads are kept with their reason and a retry button
- [x] A18 Two defects found in the last reading: the app could close when it was opened, and deleted files were still offered
- [x] A19 The app uses as little processor, memory and space as possible, with the same look (APK 1.4)
- [x] A20 Named Yoink by Muted, with its licences inside the package (APK 1.5)
- [x] A21 The outlines with curves or uneven cuts stop filling the graphics memory (APK 1.6)

## Acceptance
- Sharing a link asks for the format and the quality (or downloads directly, if chosen in the settings) without leaving the current app, and the file appears in the gallery.
- Pasting a link lists the same options as the desktop program.
- Each edition keeps its character, border, props and sprites.

## Delivery
Committed on `main` at the user's request, one commit per area.

## Evidence
- A0: no reference to Kirby left in the sources; `build.ps1 -GuiOnly` finished with exit code 0.
- A4b and A4c were added at the user's request during the implementation.
- A2: `bridge.py` was called on the PC with a public YouTube video: options in 4.3 s and the MP4 was downloaded.
- A4, A4b: the real Compose screens were rendered on the PC (14 captures); the layout matches the approved preview. Three details were corrected afterwards (gap below Settings and Downloads, mascot size in the share panel, space above the progress bar).
- NOT verified: anything running on Android (Python, ffmpeg and QuickJS on the phone, share menu, notifications, gallery, sign-in).

- A7: the user installs the APK and gave a positive opinion of the result; the individual points have not been confirmed one by one.

- A7 (user report): Instagram and Facebook download on the phone; YouTube did not.
- A8 cause: YouTube answers 403 to the direct links of some sessions (about one in three on the PC). The second attempt asked for a file with video and audio together, which YouTube no longer offers, and its error hid the 403. Besides, yt-dlp 2026.10.26 could not solve the current JavaScript challenge.
- A8 change (`engine/core.py`, `engine/sources.py`): each format is tried before it is chosen, a rejected link is replaced by the same quality in fragments (HLS), and with QuickJS only (Android) the first attempt uses neither JavaScript nor the session. Extractors updated to yt-dlp 2026.12.12 and yt-dlp-ejs 0.9.0.
- A8 checks: full suite passed (79 tests, 13 new). Real downloads on the PC with the QuickJS version of the APK, natural and with forced 403, in every video and audio format; age-restricted video, playlist, two at once and cancellation. `bridge.setup` and video downloads also ran on Linux from a read-only working folder. NOT verified on Android itself.
- A9 (user request): Riyo is a full-body figure (16 frames) with her giant scissors and her respirator. The user corrected the hair several times: spikes, a hanging ponytail, too many symmetric locks ("a butterfly"), locks of the same size ("tentacles") and locks too big. The final hair is traced cell by cell from the anime frame sent by the user, a little smaller than there. The body starts from an existing sprite; hair, mask, scissors, colours and animation were made for this project.
- A10 (user request): Kotonoha was drawn from scratch (16 frames): long straight hair, violet eyes, school uniform with bow and pleated skirt, bloody kitchen knife with a glint and a falling drop.
- A11 (user request): the first versions of A9 and A10 used pixels half the size of the others and broke the set. Riyo, Kotonoha, Rebecca and Lain were redrawn on the grid of Rias and Maka: big pixels (the strip is shown at 2x), one-cell black outline, four or five flat tones per material, small face with two-row eyes. Cells per frame: Riyo 85x63, Rebecca 70x53, Kotonoha 44x56; every portrait is a 26x26 drawing stored at 52x52. Rebecca keeps the pose of her first sprite (with a sadistic grin, asked for by the user) and Lain the haircut of her first portrait. Rias and Maka were not touched.
- A9, A10 and A11 were seen in the desktop window and in the Compose screens rendered on the PC (home, share panel, edition buttons). APK 1.1 and `YTDownloader.exe` were rebuilt and contain the same sprite files as `desktop/assets/sprites/`. The three README pictures in `docs/` are up to date. The scripts that draw the sprites are kept in `preview/fuente-sprites/estilo-comun/` (ignored by Git).
- A12 (user report with APK 1.1): YouTube said that the site asks for a session and YouTube was not in the list. Two causes: `Sessions.SITES` did not include it, and since mid-December 2026 YouTube rejects many networks with "Sign in to confirm you're not a bot", also for public videos (yt-dlp issues 18300 and 10128). The raw error of the phone is not known: the log only kept the translated message.
- A12 change: YouTube is the first site of the list, with Google's page, the unmodified identity of the web view (as Metrolist and YTDLnis do) and `LOGIN_INFO` as proof of having signed in; the web view forgets the session after copying it, because YouTube renews the one of an open page. The engine recognises the blocked network, tries again through IPv4 and keeps what worked; the app says to change the network or sign in, with a retry button. The prepared player is kept (three files of 5 MB), which halves the wait of QuickJS. The log keeps the raw causes.
- A12 checks: `tests.test_youtube` and `tests.test_media` passed (38, 3 new). On the PC, YouTube's real rejection was obtained with the TV client and went through `bridge.analyze` with the right message and log; the cookies file of the app counts as an account for yt-dlp (made-up values, which YouTube cancels); prepared player 23 s, then 12 s; Google's sign-in page answers 200 to the identity of a web view. The settings and the failed share were rendered on the PC. NOT verified: signing in with a real account, and anything on the phone.

- A13 (user report with APK 1.2, USB debugging authorised by the user): the log of the phone showed that YouTube's formats were found and that the download failed with "ffmpeg is not installed". `ffmpeg` and `ffprobe` never started since the first APK because `build.gradle.kts` excluded the package with five libraries they need (libc++_shared, libcrypto, libandroid-support, libandroid-posix-semaphore, libexpat). YouTube gives video and audio apart, so nothing could be merged; other sites give one file, so they worked. This corrects A8 and A12: the 403 answers and the blocked network exist, but they were not the main cause.
- A13 change: the task `FfmpegSupport` packs those five libraries (`libsupport.zip.so`), and `bridge.setup` starts both programs once and writes the reason in the log if they fail. When YouTube asks for a session, the engine waits 4, 10, 20 and 40 s before giving up (it was 26 s in all) and the wait can be cancelled.
- A13 checks on the phone (Xiaomi, Android 17): the 49:33 video of the user at 144p was downloaded, merged and saved in about 65 s, and decoded on the PC without errors; a short video in MP4 and MP3 at 128 kbps; a GIF from another site. Every library reached by the native programs is in the APK (81 checked, none missing). YouTube rejected many of the requests of that night in bursts of 10 to 75 s. The release package was tried too: YouTube rejected it four times, the last wait worked, and the video was saved and announced in a notification.
- A14: the panel shows the formats as buttons and the qualities as a list, and remembers the last format. If the system makes the panel again (dark mode, for example), the question stays. Seen on the phone in the six editions.
- A15: `DownloadWidget.kt` and `WidgetArt.kt` draw the scene, `tools/widget_frames.py` the frames (corners and tiles that fit any size). Parts are placed as fractions because launchers report sizes that are not the real ones. Seen in a real widget host inside the app: six editions, six sizes, live progress, and each button opens what it says. NOT verified: the widget in the launcher of the phone and the buttons "Añadir", because they would change the user's home screen.
- A15 detail: until the app draws it, the widget asks to open the app, because some phones do not start apps in the background.
- A18, crash: it happened once, when the app was opened with widgets installed. The thread of the widget was the first to touch the list of downloads while a screen was being composed, and Compose does not allow a state born that way. `App` now creates that list at the start. Forced on the phone: it failed 3 of 3 times before the change and 0 of 3 after it; the release package was opened 15 times with widgets and did not close.
- A18, deleted files: the list and the widget leave out what is no longer in the gallery (deleted, or in the trash of the phone), and show it again if it is restored. It is checked when the app comes to the front and when the widget is drawn.
- A16: 88 tests passed after the split; `YTDownloader.exe`, `ytdl.exe` and the APK were rebuilt with the new build scripts.
- A7, what was seen on the phone: engine, share panel (opened with a direct intent, not from the share menu), gallery, settings and Google's sign-in page. The final notification was read from the system. Still to confirm: share menu and icon change.
- A19 (user request: no wasted memory or processor), measured on the phone (Xiaomi, 1220x2712 at 120 Hz) with the release package, 1.3 against 1.4:

| | 1.3 | 1.4 |
|---|---|---|
| Opening | 275 ms | 215 ms |
| Processor in the first 9 s | 5.1 s | 2.6 s |
| On the screen, moving (percentage of one core) | 51 %, always | about 25 %, until 11 s after the last touch |
| On the screen, at rest | 51 % | 0 % |
| Memory on the screen | 203 MB | 97 MB (53 of them are the four window buffers) |
| In the background | 169 MB and 4.5 % | no process |
| APK | 86.9 MB | 66.6 MB |

- A19, movement: `Clock` is the only clock of the characters and particles, 20 frames per second drawn together. It stops 11 s after the last touch. Not 10: the system frees the graphics that were not used in 10 s, but only if something is drawn.
- A19, memory: Python (50 MB) starts with the first link and not with the app. `Rest` ends the process 3 s after leaving, because Python cannot be unloaded, unless something is pending: a download, a search, options without an answer, a sign-in or the file picker. Pictures live only in graphics memory while a screen uses them. The panels are cropped to their drawing (`tools/mobile_assets.py`) and `Scenery` paints the flat part; the numbers of both files go together. The fades of the loading screen use no layer of their own (18 MB).
- A19, size: unused code and resources are removed from the release (`proguard-rules.pro`, `res/raw/keep.xml` for what is found by its name) and the console font lost its icons (2.9 to 0.4 MB, same drawing). The code keeps its names (0.3 MB), so the errors of the record can be read.
- A19, consequences that had to be solved: the numbers of the downloads start with the clock, because the notice of a second download replaced the one of the first; the open panel is kept when the user comes back; the widgets are drawn again only if something changed.
- A19 checks on the phone: the six editions and their widgets look the same; question panel (left open, answered, cancelled), slow download cancelled, failure and retry, sign-in page kept when leaving. With the release package: MP4 and GIF from another site, and MP3 from YouTube. No crashes and no files of the tests left. A YouTube video in MP4 was saved with the diagnostic build of this code; the three attempts with the release package were rejected by YouTube while looking for the video, after many requests of the same night.
- What cannot be reduced here: ffmpeg is half of the APK (83 MB once unpacked) and the extractors of every site are 7 MB.
- A20: `applicationId` and the signing key are the ones of the older versions, so 1.5 installs over them. The old downloads stay in the list, which keeps their addresses, and the new ones go to the `Yoink` folders. Two pictures of Lain had a sliver of the next frame on one side. Package, signature and screens checked on the PC.
- A20 on the phone (2026-12-25, the published APK 1.5 over 1.4): keeps the edition, the list and the permissions; opens in 225 to 270 ms with the new name; MP4 (720p) and MP3 from YouTube and a GIF from Wikimedia saved in the `Yoink` folders; a removed video gives a clear error; the question panel lists formats and qualities. No crashes, 0 % of processor at rest and no process after leaving. Not tried: icon change, share menu by hand and widget in the launcher (the phone does not accept touches from the PC).
- A19, correction: the 97 MB of the table were measured only with Maka. Graphics memory at rest by edition, same code and conditions: Lain 54, Rebecca 56, Maka 58, Riyo 80, School Days 83 and Rias 117 MB. The release package with Rias uses 139 to 160 MB in total. Version 1.5 did not change the drawing, so this comes from 1.4. Solved in A21.
- A21, cause: to smooth an outline with curves or uneven cuts, the GPU draws it in an atlas of 1024x1536 with four samples per pixel, about 7.5 MB for every frame on its way. The portraits of the six buttons move seven times per second and were clipped with that outline, so the atlas never went away.
- A21, solution: `Plates.kt` paints each outline once, as a mask of one byte per pixel; the colours, the gradient and the portraits are drawn through it. Where the sides are straight, the mask holds only the corners and one column that stretches. A first version kept complete pictures in the graphics memory and was discarded: creating them added 22 ms to the opening.
- A21 on the phone (Xiaomi, 1220x2712), graphics memory at rest in MB; about 50 are the four window buffers of the system:

| | Rias | Riyo | School Days | Maka | Rebecca | Lain |
|---|---|---|---|---|---|---|
| Before | 100 to 124 | 78 to 80 | 83 | 58 | 56 | 54 |
| After | 58 | 55 | 53 | 52 | 50 | 49 |

- A21, release package: Riyo from 113 to 87 MB in total and Rias from 139-160 to about 91; opening 214 and 216 ms (median of ten cold starts; 225 with the updates of `updates.md`, less than what the measure varies); 24 and 25 % of a core while it moves, 0 at rest. Same look: in the area of the buttons fewer than 1,000 of 1.9 million pixels change by more than 8 of 255, always in the smoothing of an edge. Settings, question panel and progress bar were looked at one by one. A build of this code is installed on the phone of the user.

## Next step
Publish A21 with 1.6 when the user says (see `updates.md`). Confirm on the phone: A12b, the widget in the launcher and the rest of A7.
