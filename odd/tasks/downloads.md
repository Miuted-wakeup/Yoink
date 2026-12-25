# Mis descargas (1.8) & Widget resize

## Objective
Turn «Mis descargas» into a visual, fast, filterable list in the 5 normal Android editions and an in-console list in Lain, improve `Notice` bitmap/timer lifecycle, and fix widget stretching, animation, and live download progress on Android 12+ and HyperOS.

## Scope
Android app: «Mis descargas» in the 5 normal editions and Lain's console, `Notice` lifecycle, and home-screen widgets.

## Decisions
- `Notice.kt`: recycle loaded bitmaps and `SignalPlayer` 500 ms after close, and replace the 250 ms polling loop with a single delay saving remaining ms on stop/hide.
- 5 normal editions: `DownloadMedia.kt` and `DownloadsPanel.kt` reuse `Drawer`, `Cover`, `Glyph` (`NOTE`, `MORE_VERT`), and edition tokens. 16:9 thumbnails (`150.u × 84.u`), center-cropped, embedded music cover or note glyph over edition color, artist below title when known, bottom-right duration badge (`GIF` for GIF, none for photos), max 2-line title without extension, clean `site · type · size` metadata without `"desconocido"` or stray dots, transient filters (non-empty only, hidden when 1 type), date groups (`Hoy`, `Esta semana`, `Antes`), tap opens file (distinguishing missing files from files with no available viewer app so existing files are never removed from the list), `⋮` menu offers `Compartir` and `Quitar de la lista` (does not delete file).
- Metadata persistence: optional `site`, `duration`, and `artist` fields (`optString`/`optLong`) on `History.Entry` with atomic debounced writes so old histories stay readable and new ones do not break older versions.
- Thumbnails: key-based `pin`/`unpin`, cancellation-safe `withContext` decoding, `Semaphore(2)`, 35 ms settle delay, LRU max 24, negative cache, and 500 ms delayed recycle.
- Lain console: `ConsoleDownloads.kt` renders untinted bordered thumbnails inside the console 10 at a time, with clickable rows/filters and commands `carpeta`, `abrir <n>`, `compartir <n>`, `buscar <texto>`, `mas`, `reintentar`, `quitar` (accent/case insensitive, listed in `ayuda`). Empty filter shows «no hay canciones/videos/fotos en tus descargas» with filters when other downloads exist; two-line wrapped titles align with the title column; `NAVI` hides when the console has downloaded rows or tokens.
- Widget resize and live progress: HyperOS (`com.mi.android.globallauncher`) throws an internal `LateInitializationError` inside `MiuiWidgetManager._notifyWidgetSizeOptions` and never invokes `onAppWidgetOptionsChanged()`. Android 12+ uses `RemoteViews(Map<SizeF, RemoteViews>)` with 9 responsive breakpoints, opaque `RGB_565` `centerCrop` scenes, shared 8-piece pinned border, `fitCenter` status/buttons/emblem, `compact` short-wide layout, `topClear = 16f` eye framing, and static per-edition root layouts (`widget_*.xml`) with inline `ViewFlipper` figures so `updateAppWidget()` recycles the layout in place via `reapply()` without resetting or flickering the character animation. Because `partiallyUpdateAppWidget()` discards `mSizedRemoteViews` on Android 12+, download progress calls `updateAppWidget()` with the full map while caching static art (scenes, border frames, emblem, buttons) for the duration of the download and releasing it when idle, throttled to 2.5 s (immediate on start, phase change, save, finish, or failure), with single-size fallback if the system rejects the map; Android 10–11 keeps `partiallyUpdateAppWidget()`.

## Tasks
- [x] Notice bitmap recycle and single-delay timer
- [x] «Mis descargas» for the 5 normal editions (thumbnails, filters, dates, overflow menu, missing vs no-app handling)
- [x] Lain in-console downloads (`carpeta`, `abrir`, `compartir`, `buscar`, `mas`, `reintentar`, `quitar`, empty-filter feedback)
- [x] Responsive widget resize, static per-edition layouts, cached live progress on Android 12+, and single-size fallback
- [x] README, notes, builds, and on-device verification
