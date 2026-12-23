# Android app

## Objective
Android version of the universal downloader with the same six editions, plus a share target: share a video or GIF from any app, choose this one, and it is downloaded to the gallery.

## Problem and why
Downloads happen mostly on the phone, where the desktop program is not available.

## Scope
- `android/` Gradle project: Kotlin + Jetpack Compose, minSdk 29, arm64-v8a, sideloaded APK.
- The Python engine (`core.py`, `media.py`, `engines.py`, `universal.py`) is reused as is through Chaquopy; ffmpeg and QuickJS come from the youtubedl-android packages.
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
- [x] A6 Release APK built (`build-android.ps1` → `dist/Descargador.apk`)
- [ ] A7 Installed and tried on the phone: engine, share menu, icon change, notifications, gallery
- [x] A8 YouTube downloads failed on the phone: cause found, engine corrected, APK 1.1 built
- [ ] A8b YouTube download confirmed on the phone with APK 1.1
- [x] A9 Riyo sprite redrawn at the level of Rias and Maka, in both programs
- [x] A10 School Days sprite (Kotonoha) redrawn at the same level, in both programs
- [x] A11 The six characters in one pixel-art style (the one of Rias and Maka), in both programs

## Acceptance
- Sharing a link downloads the best quality without leaving the current app, and the file appears in the gallery.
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
- A8 change (`core.py`, `engines.py`): each format is tried before it is chosen, a rejected link is replaced by the same quality in fragments (HLS), and with QuickJS only (Android) the first attempt uses neither JavaScript nor the session. Extractors updated to yt-dlp 2026.12.12 and yt-dlp-ejs 0.9.0.
- A8 checks: full suite passed (79 tests, 13 new). Real downloads on the PC with the QuickJS version of the APK, natural and with forced 403, in every video and audio format; age-restricted video, playlist, two at once and cancellation. `bridge.setup` and video downloads also ran on Linux from a read-only working folder. NOT verified on Android itself.
- A9 (user request): Riyo is a full-body figure (16 frames) with her giant scissors and her respirator. The user corrected the hair several times: spikes, a hanging ponytail, too many symmetric locks ("a butterfly"), locks of the same size ("tentacles") and locks too big. The final hair is traced cell by cell from the anime frame sent by the user, a little smaller than there. The body starts from the sprite of GiojoMugen and God of Mugen (see `CREDITS.md`); hair, mask, scissors, colours and animation were made for this project.
- A10 (user request): Kotonoha was drawn from scratch (16 frames): long straight hair, violet eyes, school uniform with bow and pleated skirt, bloody kitchen knife with a glint and a falling drop.
- A11 (user request): the first versions of A9 and A10 used pixels half the size of the others and broke the set. Riyo, Kotonoha, Rebecca and Lain were redrawn on the grid of Rias and Maka: big pixels (the strip is shown at 2x), one-cell black outline, four or five flat tones per material, small face with two-row eyes. Cells per frame: Riyo 85x63, Rebecca 70x53, Kotonoha 44x56; every portrait is a 26x26 drawing stored at 52x52. Rebecca keeps the pose of the sprite of yaomon17 and Lain the haircut of the portrait of 1X03. Rias and Maka were not touched.
- A9, A10 and A11 were seen in the desktop window and in the Compose screens rendered on the PC (home, share panel, edition buttons). APK 1.1 and `YTDownloader.exe` were rebuilt and contain the same sprite files as `assets/sprites/`. The three README pictures in `docs/` are up to date. The scripts that draw the sprites are kept in `preview/fuente-sprites/estilo-comun/` (ignored by Git).

## Next step
Confirm A8b and the points of A7, then prepare the public repository.
