package com.descargador

import android.content.Context
import android.graphics.Bitmap
import android.media.MediaMetadataRetriever
import android.net.Uri
import android.os.Handler
import android.os.Looper
import android.provider.MediaStore
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.asImageBitmap
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.delay
import kotlinx.coroutines.isActive
import kotlinx.coroutines.sync.Semaphore
import kotlinx.coroutines.sync.withPermit
import kotlinx.coroutines.withContext
import java.io.File
import java.text.Normalizer
import java.util.Calendar
import java.util.Locale
import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.Executors

enum class DownloadKind(val label: String) {
    VIDEO("Videos"),
    MUSIC("Música"),
    PHOTO("Fotos"),
}

enum class DateBucket(val label: String) {
    TODAY("Hoy"),
    THIS_WEEK("Esta semana"),
    EARLIER("Antes"),
}

/** Formatting, filtering, date grouping, and metadata extraction for downloaded files. */
object DownloadMedia {
    private val EXTENSION_REGEX = Regex("""\.[A-Za-z0-9]{1,5}$""")
    private val COMBINING_MARKS = Regex("""\p{M}+""")
    private val VIDEO_EXTS = setOf("mp4", "mkv", "webm", "mov", "avi", "m4v", "3gp", "ts")
    private val AUDIO_EXTS = setOf("mp3", "m4a", "opus", "ogg", "flac", "wav", "aac", "weba")
    private val IMAGE_EXTS = setOf("jpg", "jpeg", "png", "webp", "gif", "bmp", "heic", "heif", "avif")
    private val metaPool = Executors.newFixedThreadPool(2)
    private val main = Handler(Looper.getMainLooper())
    private val probing = ConcurrentHashMap.newKeySet<String>()

    fun downloadKind(mime: String, title: String): DownloadKind? {
        val lower = mime.lowercase(Locale.US)
        return when {
            lower.startsWith("video/") -> DownloadKind.VIDEO
            lower.startsWith("audio/") -> DownloadKind.MUSIC
            lower.startsWith("image/") -> DownloadKind.PHOTO
            else -> when (extension(title)) {
                in VIDEO_EXTS -> DownloadKind.VIDEO
                in AUDIO_EXTS -> DownloadKind.MUSIC
                in IMAGE_EXTS -> DownloadKind.PHOTO
                else -> null
            }
        }
    }

    fun isGif(mime: String, title: String): Boolean =
        mime.equals("image/gif", ignoreCase = true) || extension(title) == "gif"

    private fun extension(title: String): String {
        val dot = title.lastIndexOf('.')
        if (dot <= 0 || dot == title.lastIndex) return ""
        val ext = title.substring(dot + 1).lowercase(Locale.US)
        return if (ext.length in 1..5 && ext.all { it.isLetterOrDigit() }) ext else ""
    }

    /** Strips a trailing file extension while keeping dots inside the title itself. */
    fun cleanTitle(title: String): String {
        val match = EXTENSION_REGEX.find(title)
        return if (match != null && match.range.first > 0) title.substring(0, match.range.first) else title
    }

    fun formatDuration(ms: Long): String {
        if (ms <= 0L) return ""
        val totalSeconds = ms / 1000L
        val hours = totalSeconds / 3600L
        val minutes = (totalSeconds % 3600L) / 60L
        val seconds = totalSeconds % 60L
        return if (hours > 0L) "%d:%02d:%02d".format(Locale.US, hours, minutes, seconds)
        else "%d:%02d".format(Locale.US, minutes, seconds)
    }

    fun formatFileType(mime: String, title: String): String {
        val ext = extension(title)
        if (ext.isNotEmpty()) return if (ext == "jpeg") "JPG" else ext.uppercase(Locale.US)
        val subtype = mime.substringAfter('/', "").substringBefore(';').trim().lowercase(Locale.US)
        return when (subtype) {
            "", "*", "octet-stream" -> ""
            "mpeg" -> "MP3"
            "mp4" -> if (mime.startsWith("audio/", ignoreCase = true)) "M4A" else "MP4"
            "x-matroska" -> "MKV"
            "jpeg" -> "JPG"
            "quicktime" -> "MOV"
            else -> subtype.removePrefix("x-").uppercase(Locale.US).takeIf { it.length <= 5 }.orEmpty()
        }
    }

    fun cleanArtist(raw: String?): String {
        val trimmed = raw?.trim().orEmpty()
        val lower = trimmed.lowercase(Locale.US)
        return if (trimmed.isEmpty() || lower == "<unknown>" || lower == "unknown" || lower == "desconocido") "" else trimmed
    }

    fun badgeText(entry: History.Entry): String = when {
        isGif(entry.mime, entry.title) -> "GIF"
        downloadKind(entry.mime, entry.title) in setOf(DownloadKind.VIDEO, DownloadKind.MUSIC) -> formatDuration(entry.duration)
        else -> ""
    }

    fun rowMeta(entry: History.Entry): String = listOfNotNull(
        entry.site.trim().ifEmpty { null },
        formatFileType(entry.mime, entry.title).ifEmpty { null },
        if (entry.size > 0L) formatSize(entry.size) else null,
    ).joinToString(" · ")

    fun consoleMeta(entry: History.Entry): String {
        val kind = downloadKind(entry.mime, entry.title)
        val site = entry.site.trim().lowercase(Locale.getDefault())
        val type = formatFileType(entry.mime, entry.title).lowercase(Locale.US)
        val duration = if (kind == DownloadKind.VIDEO || kind == DownloadKind.MUSIC) formatDuration(entry.duration) else ""
        return listOfNotNull(
            site.ifEmpty { null },
            type.ifEmpty { null }.takeIf { kind != DownloadKind.VIDEO || site.isEmpty() },
            duration.ifEmpty { null },
            if (entry.size > 0L) formatSize(entry.size) else null,
        ).joinToString(" · ")
    }

    fun dateBucket(timeMs: Long, nowMs: Long = System.currentTimeMillis()): DateBucket {
        val start = Calendar.getInstance().apply {
            timeInMillis = nowMs
            set(Calendar.HOUR_OF_DAY, 0)
            set(Calendar.MINUTE, 0)
            set(Calendar.SECOND, 0)
            set(Calendar.MILLISECOND, 0)
        }
        val todayStart = start.timeInMillis
        if (timeMs >= todayStart) return DateBucket.TODAY
        start.add(Calendar.DAY_OF_YEAR, -6)
        return if (timeMs >= start.timeInMillis) DateBucket.THIS_WEEK else DateBucket.EARLIER
    }

    fun normalizeText(text: String): String =
        COMBINING_MARKS.replace(Normalizer.normalize(text.lowercase(Locale.getDefault()), Normalizer.Form.NFD), "")

    /** Reads duration (ms) and artist from a local file before publishing or deleting it. */
    fun probeFile(file: File, mime: String): Pair<Long, String> {
        val kind = downloadKind(mime, file.name)
        if (kind != DownloadKind.VIDEO && kind != DownloadKind.MUSIC) return 0L to ""
        val retriever = MediaMetadataRetriever()
        return try {
            retriever.setDataSource(file.path)
            val duration = retriever.extractMetadata(MediaMetadataRetriever.METADATA_KEY_DURATION)?.toLongOrNull() ?: 0L
            val artist = if (kind == DownloadKind.MUSIC) {
                cleanArtist(
                    retriever.extractMetadata(MediaMetadataRetriever.METADATA_KEY_ARTIST)
                        ?: retriever.extractMetadata(MediaMetadataRetriever.METADATA_KEY_ALBUMARTIST),
                )
            } else ""
            (if (duration > 0L) duration else -1L) to artist
        } catch (_: Exception) {
            -1L to ""
        } finally {
            runCatching { retriever.release() }
        }
    }

    /** Reads duration (ms) and artist from a gallery uri; returns -1 ms when probed without a duration. */
    fun probeUri(context: Context, uri: Uri, mime: String, title: String = ""): Pair<Long, String> {
        val kind = downloadKind(mime, title)
        if (kind != DownloadKind.VIDEO && kind != DownloadKind.MUSIC) return 0L to ""
        var duration = 0L
        var artist = ""
        runCatching {
            val cols = if (kind == DownloadKind.MUSIC) {
                arrayOf(MediaStore.MediaColumns.DURATION, MediaStore.Audio.AudioColumns.ARTIST)
            } else {
                arrayOf(MediaStore.MediaColumns.DURATION)
            }
            context.contentResolver.query(uri, cols, null, null, null)?.use { cursor ->
                if (cursor.moveToFirst()) {
                    duration = cursor.getLong(0)
                    if (kind == DownloadKind.MUSIC && cursor.columnCount > 1) {
                        artist = cleanArtist(cursor.getString(1))
                    }
                }
            }
        }
        if (duration <= 0L || (kind == DownloadKind.MUSIC && artist.isEmpty())) {
            val retriever = MediaMetadataRetriever()
            try {
                retriever.setDataSource(context, uri)
                if (duration <= 0L) {
                    duration = retriever.extractMetadata(MediaMetadataRetriever.METADATA_KEY_DURATION)?.toLongOrNull() ?: 0L
                }
                if (kind == DownloadKind.MUSIC && artist.isEmpty()) {
                    artist = cleanArtist(
                        retriever.extractMetadata(MediaMetadataRetriever.METADATA_KEY_ARTIST)
                            ?: retriever.extractMetadata(MediaMetadataRetriever.METADATA_KEY_ALBUMARTIST),
                    )
                }
            } catch (_: Exception) {
                // Keep whatever MediaStore returned.
            } finally {
                runCatching { retriever.release() }
            }
        }
        return (if (duration > 0L) duration else -1L) to artist
    }

    /** Schedules off-main-thread probing once for an older video or song entry missing cached metadata. */
    fun ensureMetadata(context: Context, entry: History.Entry) {
        if (entry.duration != 0L) return
        val kind = downloadKind(entry.mime, entry.title)
        if (kind != DownloadKind.VIDEO && kind != DownloadKind.MUSIC) return
        if (!probing.add(entry.uri)) return
        val app = context.applicationContext
        val uri = Uri.parse(entry.uri)
        metaPool.execute {
            try {
                val (duration, artist) = probeUri(app, uri, entry.mime, entry.title)
                main.post { History.updateMeta(entry.uri, duration, artist) }
            } finally {
                probing.remove(entry.uri)
            }
        }
    }
}

/**
 * Bounded thumbnail cache with concurrency throttling, scroll-settle debounce, and delayed bitmap recycling.
 * Prevents unbounded memory growth when scrolling quickly through 200+ downloads.
 */
@OptIn(ExperimentalCoroutinesApi::class)
object DownloadThumbs {
    private const val MAX_ENTRIES = 24
    private const val MAX_JOB_COVERS = 8
    private const val RECYCLE_DELAY_MS = 500L
    private const val SETTLE_DELAY_MS = 35L

    private val lock = Any()
    private val main = Handler(Looper.getMainLooper())
    private val dispatcher = Dispatchers.IO.limitedParallelism(2)
    private val gate = Semaphore(2)
    private val missing = HashSet<String>()
    private val pinCounts = HashMap<String, Int>()
    private val detached = HashMap<String, MutableList<Bitmap>>()
    private val lru = object : LinkedHashMap<String, Pair<Bitmap, ImageBitmap>>(MAX_ENTRIES + 4, 0.75f, true) {
        override fun removeEldestEntry(eldest: MutableMap.MutableEntry<String, Pair<Bitmap, ImageBitmap>>?): Boolean {
            if (size <= MAX_ENTRIES || eldest == null) return false
            detachLocked(eldest.key, eldest.value.first)
            return true
        }
    }
    private val jobCovers = object : LinkedHashMap<Int, ImageBitmap>(MAX_JOB_COVERS + 2, 0.75f, true) {
        override fun removeEldestEntry(eldest: MutableMap.MutableEntry<Int, ImageBitmap>?): Boolean = size > MAX_JOB_COVERS
    }

    fun key(uri: String, sidePx: Int): String = "$uri@$sidePx"

    fun peek(key: String): ImageBitmap? = synchronized(lock) { lru[key]?.second }

    fun isMissing(key: String): Boolean = synchronized(lock) { key in missing }

    fun pin(key: String) {
        synchronized(lock) {
            pinCounts[key] = (pinCounts[key] ?: 0) + 1
        }
    }

    fun unpin(key: String) {
        val toRecycle = synchronized(lock) {
            val next = (pinCounts[key] ?: 0) - 1
            if (next <= 0) {
                pinCounts.remove(key)
                detached.remove(key)
            } else {
                pinCounts[key] = next
                null
            }
        }
        if (!toRecycle.isNullOrEmpty()) recycleLater(toRecycle)
    }

    suspend fun load(context: Context, uri: Uri, mime: String, sidePx: Int): ImageBitmap? {
        val cacheKey = key(uri.toString(), sidePx)
        synchronized(lock) {
            lru[cacheKey]?.let { return it.second }
            if (cacheKey in missing) return null
        }
        delay(SETTLE_DELAY_MS)
        val app = context.applicationContext
        return gate.withPermit {
            synchronized(lock) {
                lru[cacheKey]?.let { return@withPermit it.second }
                if (cacheKey in missing) return@withPermit null
            }
            var created: Bitmap? = null
            try {
                val bitmap = withContext(dispatcher) {
                    Gallery.pictureBitmap(app, uri, sidePx, sidePx, mime)?.also {
                        created = it
                        if (!coroutineContext.isActive) {
                            it.recycle()
                            created = null
                        }
                    }
                }
                if (bitmap == null || bitmap.isRecycled) {
                    if (created == null) {
                        synchronized(lock) {
                            if (missing.size > 400) missing.clear()
                            missing.add(cacheKey)
                        }
                    }
                    return@withPermit null
                }
                val image = bitmap.asImageBitmap()
                val evicted = synchronized(lock) {
                    val old = lru.put(cacheKey, bitmap to image)
                    if (old != null && old.first !== bitmap) old.first else null
                }
                created = null
                if (evicted != null) {
                    synchronized(lock) { detachLocked(cacheKey, evicted) }
                }
                image
            } finally {
                created?.let { if (!it.isRecycled) it.recycle() }
            }
        }
    }

    suspend fun loadJobCover(analysis: Analysis): ImageBitmap? {
        synchronized(lock) { jobCovers[analysis.id]?.let { return it } }
        return gate.withPermit {
            synchronized(lock) { jobCovers[analysis.id]?.let { return@withPermit it } }
            val image = withContext(dispatcher) { Finder.cover(analysis) } ?: return@withPermit null
            synchronized(lock) { jobCovers[analysis.id] = image }
            image
        }
    }

    /** Clears all cached thumbnails and schedules native bitmap recycling after exit transitions finish. */
    fun releaseAll() {
        val toRecycle = synchronized(lock) {
            val list = ArrayList<Bitmap>(lru.size)
            for ((k, value) in lru) {
                if ((pinCounts[k] ?: 0) <= 0) list.add(value.first)
                else detached.getOrPut(k) { ArrayList(1) }.add(value.first)
            }
            lru.clear()
            missing.clear()
            jobCovers.clear()
            list
        }
        if (toRecycle.isNotEmpty()) recycleLater(toRecycle)
    }

    private fun detachLocked(key: String, bitmap: Bitmap) {
        if ((pinCounts[key] ?: 0) <= 0) recycleLater(listOf(bitmap))
        else detached.getOrPut(key) { ArrayList(1) }.add(bitmap)
    }

    private fun recycleLater(bitmaps: List<Bitmap>) {
        main.postDelayed({
            bitmaps.forEach { if (!it.isRecycled) it.recycle() }
        }, RECYCLE_DELAY_MS)
    }
}
