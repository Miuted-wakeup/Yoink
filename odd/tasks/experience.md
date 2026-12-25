# Experience

## Objective
Using Yoink takes fewer steps and shows only what is needed at each moment, on Windows and on the phone.

## Problem and why
The user put optimisation in the background on 2026-12-25 and asked for quality of life, experience and options.
- Windows: 24 things to touch at once for a task of three steps. "Analizar" was almost useless, because "Pegar" already analyses. While it downloaded, nothing else could be pasted. There were no thumbnails and no list of what was downloaded.
- Phone: no main button. "Pegar" was grey and small, and the largest one was "Mis descargas", repeated in the folder icon of the same screen.
- The notice of a new version was a text, and the first design repeated the character of the empty list.

## Scope
The Windows window and the main screen of the phone, as in `preview/propuestas/index.html` (not in Git): "me gusta bastante más ahora".

NOT in scope: the notice of a new version. The user gave opinions about its designs, never permission to put it in the programs.

## Constraints
- The look of each edition stays: artwork, borders, outlines, characters and textures.
- Lain is a console and stays as it is; only its notice changes.
- Everything that could be done before can still be done.

## Tasks (all inline; single writer)
- [x] E1 Windows: the panel shows the link, the options, the progress or the settings, each in its moment
- [x] E2 Windows: thumbnail and type of file before the quality; several links still work
- [x] E3 Windows: another link can be looked for while it downloads, and its download waits in a queue
- [x] E4 Windows: "Mis descargas", what to do when a download ends, and Ctrl+V anywhere
- [ ] E5 Notice of a new version: IN DESIGN, nothing of it goes into the programs until the user says so. A pop-up window, ultra decorated, with the character, something of theirs or the sprite (user, 2026-12-25): the three, for the six editions and moving, in `preview/aviso/emergente/index.html` (not in Git). The design is complete and waits for their permission (`preview/aviso/emergente/elegidas`: page, pieces, `elegidas.json` with the choice, and the scripts that make them). A pop-up window with the character, with other pictures than the artwork behind it. Two moments. When there is a newer version: "Novedades", "Actualizar" and the face they chose (Rias 3, Riyo 1, Rebecca 1, Maka 3, School Days 3, Lain 7). The first time the app is opened after updating, and only then: "Versión 1.7", "Ver cambios", which opens the page of the release, and one of the other faces they asked to keep, at random and never the last one again (Rias 5 and 1, Riyo 2, Rebecca 3, Maka 4, 5 and 6, Lain 6, 8 and 9; School Days 4, 5 and 6, in the style of the anime, because they turned down another one for changing it). The face moves once when the window comes in and then stays still; on the PC, again under the mouse. On the PC the window stays until it is closed or updated. On the phone it has its own size (288x130 units), goes in the lower right corner of the artwork, over no button, and leaves by itself after 25 seconds: if it was not pressed, it does not come back until the next version. Two exceptions there: School Days in the upper left, because in the other corner it hides the face of Kotonoha, and Lain under her picture, over no text. The changes should also be in the settings. Meanwhile, a new version is only said in the settings
- [x] E6 Phone: main button, last downloads and thumbnail
- [x] E7 README and its pictures

## Acceptance
- From a copied link to a download: two clicks on Windows ("Pegar", "Descargar").
- Nothing of the old window is lost: format, audio quality, metadata, cover, subtitles, playlist, session, folder and record are in "Ajustes".
- The window works from 1060x660 to a full screen in the six editions.

## Delivery
TDD off, no new tests and no commits unless the user asks (their rules). Nothing is published without their word. It goes in 1.7. The user divided it on 2026-12-25 from what was done before, which is 1.6 (`updates.md` and A21 of `android-app.md`, with the window and the main screen of 1.5).

## For the future: the default edition, plain and customisable
The user decided on 2026-12-25 to make two editions, as CrystalDiskInfo does: this one, ultra decorated with its characters, and later a plain one that people can customise, when the design and the functions are final. The study of a universal notice (`preview/aviso/mesa`, not in Git) is for that one:
- Required: three colours (background, accent, text). Everything else comes from them if it is not given.
- Optional, for the whole theme: shape of the outlines and font.
- Optional, for the notice: title, phrase, button, pattern of the background, picture, frame, corner and entrance.
- Rule of the base: a text that could not be read over its background (contrast under 4.5) is changed for white or black. Tried in the test bench with 1,200 combinations at random: all can be read and nothing gets out of its box.
- Three bases to choose from: window, card and tab. Today the style is decided by the name of the edition in about 60 lines (29 in `desktop`, 30 in the phone app): custom themes need that to become data, and the notice would be the first piece made that way.

## Evidence
- User on the notice (2026-12-25): the words would be "Novedades" or "Actualiza"; they like the idea of the window (seen in Lain) and the lifted corner "no queda bien" for all; "nunca te di permiso de que aplicaras el indicador". The drawings and the code that was taken out are in `preview/aviso` (not in Git).
- Windows, by moment: `_layout` in `desktop/gui.py` puts in its place what is needed and hides the rest over a background that is already painted, so nothing blinks. From a copied link to a download: "Pegar" and "Descargar".
- The engine does several jobs at once in the same process (`desktop/service.py`): each message carries the number of its job. Tried: a link found while another downloads, one of two cancelled, closing in the middle of a download (no processes nor temporary files left).
- `preview/desktop-tools/use_check.py source first|second`: every step passes, no errors in the window. Six editions, from 1060x660 to 1500x900.
- Packed program: opens in 0.46 s, 24.0 MB, 0.00 % at rest, as before.
- The window reads JPEG, PNG, WebP and GIF for the thumbnails: `PIL._webp` went back into the package.
- Phone (Xiaomi, Android 17): search, thumbnail, types, download with progress, the last three downloads and going back, with a GIF, a picture and a video; no crashes.
- Without the notice: with a newer version pending, the main view of the six editions is the same picture, pixel by pixel, as without it (Windows). In the settings, a search answers there and the button opens the page of the releases.
- The final app is installed on the phone of the user, with their lists and settings as they were.
- Existing tests were not run (rule of the user).

## Next step
Before publishing 1.7, measure the memory of the phone with the new main screen: the numbers of the notes of 1.6 are from before it. The user says when the two windows go into the programs (E5); build nothing of it until they say so.
