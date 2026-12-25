# Player

## Objective
On the phone, what a link has can be seen before downloading it, and what was downloaded is played without leaving the app.

## Problem and why
Asked by the user on 2026-12-25 for 1.8 (player and link preview). Previously the app only showed a thumbnail before downloading, and every file opened in another app. The goal is a player controlled easily with swipe gestures ("controles deslizables de pantalla literalmente").

## Scope
Only the phone. On Windows the system already opens each file with the program that the user has, and a player inside the window would need a library of tens of MB.

## Decisions
- `MediaPlayer`, the player of the system: it adds nothing to the APK and reads what the app downloads (mp4, webm, mkv, mp3, m4a, opus, flac, wav) and the lists of pieces (HLS) of the previews.
- Gestures of the user: vertical on the right half, volume; horizontal, forward and back; vertical on the left half, brightness. They wrote "lado derecho" for both; the second one can only be the left.
- A band along each side of the screen is left to the gestures of the system.
- Every gesture has a button too: the volume and the brightness are in "Más opciones".
- The brightness is only of the window of the player, so it comes back by itself when leaving.
- Nothing works while it is not seen: leaving the player ends it, and it goes on later from the same second, on pause.
- The preview is the lightest version with picture and sound together, near 480p. The engine already knows its address when it lists the options, so it asks nothing else to the site.

## Tasks
- [x] P1 Engine: address of the light version of a link, with what its site asks for
- [x] P2 Player: play, pause, seek, speed, repeat, list, focus of the sound, headphones, place of the long videos
- [x] P3 Screen: gestures, buttons, small window, lock, turn, fit or fill, with the style of each edition
- [x] P4 It is opened from the last three, "Mis descargas", the notice, the widget and the panel for sharing; another app is still possible
- [x] P5 Preview from the thumbnail of the link and from the console of Lain
- [x] P6 README, notes, version 1.8 and APK
- [x] P7 On-device verification of player, gestures, controls, and previews

## Acceptance
- From the thumbnail to the video in one touch, and from a download to its video in one touch.
- 0 % of processor on pause and nothing left after leaving.
- If a site gives no light version there is only the thumbnail, without an error.

## Evidence
- Preview, verified with real links and `ffprobe`: TikTok (with page cookie), X, Streamable, SoundCloud (HLS), Imgur, Pinterest, Archive and Twitch (HLS) give picture and sound; Wikimedia gives its GIF and picture. YouTube returned 403 on one URL, so several candidates are kept and the first working one is used.
- `MediaPlayer` needs picture and sound in the same stream. HLS works with MPEG-TS segments; a site that only offers other segments shows the notice.
- On-device verification confirmed playback, swipe gestures (volume, brightness, seek, double-tap, hold 2x, pinch fit/fill), speed/repeat/lock/rotation/PiP, resume position for long videos, 0 % CPU on pause, and previews on TikTok, X, Facebook, Instagram, and Imgur.
- The icon of the app changes when no screen of it is seen (`Rest`), not when the main screen stops, so launchers do not close the player.
