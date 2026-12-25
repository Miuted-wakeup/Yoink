# Updates

## Objective
Yoink keeps working when the sites change, and says when the repository has a new version, on Windows and on the phone.

## Problem and why
yt-dlp changed 93 times in the last 30 days because the sites change. The phone can update it with a button; the Windows program cannot, so a published version stops working in weeks and nobody would know why. Nothing looks at the releases of the repository either.

## Decisions (reasoned with the user's request of 2026-12-25)
- The extractors (yt-dlp, gallery-dl and the scripts for YouTube) update by themselves: they are what breaks, they are small (5 MB) and they do not need to install anything.
- The program itself does not replace itself: it says that there is a new version and opens the page of the release, where the notes are. An unsigned program that rewrites its own `.exe` looks like malware to an antivirus, and on the phone it would need the permission to install applications.
- One look a day at most, only while the program is open and never before the window is ready. No services, no scheduled tasks, nothing in the background.
- The look happens in a process that ends (Windows) or in the one that already exists (phone): the window does not take more memory.
- It can be turned off.
- Nothing about the user is sent: only a request to GitHub and, if there is something new, another to PyPI.

## Safety of the extractors
- Every file is compared with the sha256 that PyPI publishes.
- By itself, only versions with more than 24 hours are installed: a malicious one is usually withdrawn before. The button does not wait.
- A version that asks for a newer Python than the one in the program is not installed.
- They are tried when the engine starts. If they fail, the ones of the program are used and that version is not downloaded again by itself.
- The previous folder stays until the next update, because an engine that is working may still need it.

## Tasks (all inline; single writer)
- [x] U1 The update of the phone moves to `engine/updates.py`, with the rules above, for both
- [x] U2 Windows: the engine uses it, the daily look runs in its own process, and `ytdl --update` and the console say when there is a new version; since 1.7 also the settings of the window
- [x] U3 Phone: the update is automatic and the settings show a button when there is a new version
- [x] U4 README, and the draft of the notes of the next version with the improvement in percentages (request of the user)
- [ ] U5 Windows: YouTube without Node when it gives the same qualities
- [ ] U6 The notice with the style of each edition: in design, nothing of it goes into the programs until the user says so; see E5 of `experience.md`

## Acceptance
- An old extractor version becomes the new one without touching anything, and a broken one does not stop the engine.
- A version of the program older than the last release shows the notice; the same or a newer one does not.
- Opening time, memory and processor at rest stay the same.

## Delivery
TDD off, no new tests and no commits unless the user asks (their rules). Nothing is published without their word.

## Evidence
- The version of a repository comes from the address that `github.com/<repo>/releases/latest` answers: 5 KB and no limit of requests (the API allows 60 per hour). PyPI is only asked when there is something new.
- Packed `ytdl.exe`: a newer engine is used (3.1 s the first time, 1.8 s the next ones, because what Python compiles is kept); a broken one gives way to the one of the program with a notice; an older one than the one of the program is left out. A real update from PyPI takes 7 s on the PC and 5 s on the phone.
- Phone (Xiaomi, Android 17): the newer and the broken one behave the same, with a real link; the older one was only tried on the PC. With the app open the look happens by itself 6 s after opening and is not repeated in the day. Touching the notice opens the page of the releases in the browser.
- Bug found on the way: an engine downloaded on the phone stayed in use after installing an APK with a newer one. `current` compares both now.
- Window: opens in 0.45 s and uses 24.6 MB, as in 1.5. The first opening of the day starts the search 4.7 s later in another process, which ends 3 s after.
- Phone: 87 MB with Riyo, 24 % of a core while it moves and 0 at rest; opening 225 ms (median of thirty).
- The version is one for both programs: `VERSION` in `engine/__init__.py`. `versionCode` goes up by one with each: 7 is 1.6.
- The look on the phone uses the network only with the app in front: Android gave no connection to a process of tests in the background.
- U5 not decided: YouTube blocked this network during the tests, so a 4K video could not be compared with and without Node.
- Existing tests were not run (rule of the user).
- U6, design: a sign of 246x100 with the border of the widgets and the character looking out from behind it (Lain, from a small screen). It slides in from the corner, the character comes up and the clock of the app stops both. Touching it opens the page; the cross leaves only the text, until the next version. On Windows it goes in the lower outer corner of the artwork; on the phone, in the upper corner that hides least of each picture. Discarded: a sticker with the emblem (it repeats the drawing of the empty list) and a card with the whole character. Preview that moves: `preview/aviso/index.html`, with its sources in `preview/aviso/fuentes` (not in Git).
- U6, cost: on Windows the six signs would be small finished pictures, loaded only when there is a new version; the phone already has all the art.

## Next step
The user reads the notes and the commits of 1.6, chooses its meme and says when to publish it. U5 when YouTube answers again.
