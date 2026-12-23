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

## Next step
Confirm the points of A7 and prepare the public repository.
