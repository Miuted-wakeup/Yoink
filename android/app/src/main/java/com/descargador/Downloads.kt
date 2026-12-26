package com.descargador

import android.content.Context
import android.net.Uri
import android.os.Handler
import android.os.Looper
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.graphics.ImageBitmap
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.util.concurrent.Executors
import java.util.concurrent.atomic.AtomicInteger
import kotlin.concurrent.thread

enum class Phase(val active: Boolean = true) {
    WAITING, ANALYZING, DOWNLOADING, CONVERTING, SAVING, DONE(false), FAILED(false), CANCELLED(false)
}

/** File already in the gallery. */
data class SavedFile(val uri: Uri, val name: String, val mime: String, val size: Long)

/**
 * One download. [preset] says what to take from the link, see [Analysis.pick], and [audio] is the
 * bitrate chosen for it, if any.
 */
class Job(val url: String, val preset: String, analysis: Analysis? = null, val shared: Uri? = null, val audio: String? = null) {
    val id = numbers.incrementAndGet()
    var analysis by mutableStateOf(analysis)
    var choice by mutableStateOf<Choice?>(null)
    var phase by mutableStateOf(Phase.WAITING)
    var percent by mutableFloatStateOf(-1f)
    var detail by mutableStateOf("")
    var error by mutableStateOf("")
    var needsLogin by mutableStateOf(false)
    var files by mutableStateOf<List<SavedFile>>(emptyList())

    val title get() = analysis?.title ?: url.substringAfter("://").removePrefix("www.").ifEmpty { "Archivo compartido" }

    val status
        get() = when (phase) {
            Phase.WAITING -> "En cola"
            Phase.ANALYZING -> detail.ifEmpty { "Buscando el contenido…" }
            Phase.DOWNLOADING -> detail.ifEmpty { "Descargando…" }
            Phase.CONVERTING -> "Preparando el archivo…"
            Phase.SAVING -> "Guardando en tu galería…"
            Phase.DONE -> if (error.isEmpty()) "Listo: ya está en tu galería" else error
            Phase.FAILED -> error
            Phase.CANCELLED -> "Cancelada"
        }

    private companion object {
        /** It starts with the clock: the notices of other starts of the app, with their numbers, are still there. */
        val numbers = AtomicInteger((System.currentTimeMillis() / 1000 % 1_000_000_000).toInt())
    }
}

/** What the app is doing now; shared by the screens, the share sheet and the service. */
object Downloads {
    val jobs = mutableStateListOf<Job>()
    val active get() = jobs.filter { it.phase.active }

    private val main = Handler(Looper.getMainLooper())
    private val listeners = mutableListOf<(Job) -> Unit>()

    /**
     * Creates this object before any screen. The widget reads [jobs] from another thread, and a state
     * that is born there while a screen is being composed closes the app.
     */
    fun prepare() = Unit

    fun find(id: Int) = jobs.firstOrNull { it.id == id }

    /** The same download from the beginning. */
    fun repeat(context: Context, job: Job): Job {
        forget(context, job.url)
        return add(context, Job(job.url, job.preset, job.analysis, job.shared, job.audio))
    }

    /** Takes a failed download out of every screen. */
    fun forget(context: Context, url: String) {
        Failures.remove(url)
        jobs.removeAll { it.phase == Phase.FAILED && it.url == url }
        DownloadWidget.refresh(context)
    }

    fun add(context: Context, job: Job): Job {
        jobs.add(job)
        while (jobs.size > 30 && !jobs.first().phase.active) jobs.removeAt(0)
        DownloadService.start(context, job.id)
        return job
    }

    fun cancel(job: Job) {
        if (!job.phase.active) return
        job.phase = Phase.CANCELLED
        thread { Engine.cancel(job.id) }
    }

    /** Runs [action] on the main thread every time a job ends. */
    fun onFinished(action: (Job) -> Unit) = listeners.add(action)

    fun finished(job: Job) = main.post { listeners.forEach { it(job) } }
}

/** Link of the main screen and the options found for it. */
object Finder {
    var link by mutableStateOf("")
    var analysis by mutableStateOf<Analysis?>(null)
        private set
    var busy by mutableStateOf(false)
        private set
    var message by mutableStateOf("")
        private set

    /** Whether a session may solve the error of [message]. */
    var needsLogin by mutableStateOf(false)
        private set

    /** Why it takes longer than usual, while [busy]. */
    var notice by mutableStateOf("")
        private set
    val chosen = mutableStateListOf<String>()

    /** Type of the options in sight: "video", "audio", "gif" or "image". */
    var kind by mutableStateOf("")
        private set

    /** What is chosen is already a download. */
    var sent by mutableStateOf(false)
        private set
    private var searched by mutableStateOf("")

    /** There is a link that nobody has looked for yet. */
    val typed get() = link.isNotBlank() && link != searched
    private var cover: Pair<Int, ImageBitmap>? = null

    /** Something would be lost if the app closed now: a search, a link or options that are not a download yet. */
    val waiting: Boolean
        get() {
            val url = analysis?.url ?: link
            return busy || (url.isNotBlank() && message.isEmpty() && Downloads.jobs.none { it.url == url })
        }

    private val main = Handler(Looper.getMainLooper())
    private var turn = 0

    fun search(text: String, whenReady: (Analysis?) -> Unit = {}) {
        val url = findLinks(text).firstOrNull() ?: text.trim()
        if (url.isEmpty()) return
        stop()
        val current = turn
        link = url
        searched = url
        analysis = null
        cover = null
        message = ""
        notice = ""
        sent = false
        busy = true
        thread(name = "analysis") {
            val result = runCatching {
                Engine.analyze(-current, url, Settings.cookies, Settings.playlist) { main.post { if (current == turn) notice = it } }
            }
            main.post {
                if (current != turn) return@post
                busy = false
                analysis = result.getOrNull()
                message = result.exceptionOrNull()?.message.orEmpty()
                needsLogin = (result.exceptionOrNull() as? EngineError)?.login == true
                chosen.clear()
                analysis?.let {
                    chosen.add(it.recommended.id)
                    kind = it.recommended.kind
                }
                whenReady(analysis)
            }
        }
    }

    /** Searches have negative numbers for the engine and downloads positive ones. */
    fun stop() {
        val old = turn++
        if (busy) thread { Engine.cancel(-old) }
        busy = false
    }

    fun clear() {
        stop()
        link = ""
        searched = ""
        analysis = null
        cover = null
        message = ""
        chosen.clear()
    }

    fun toggle(choice: Choice) {
        sent = false
        if (!chosen.remove(choice.id)) chosen.add(choice.id)
    }

    /** Options of another type, with the best one already chosen. */
    fun show(another: String) {
        val options = analysis?.choices.orEmpty().filter { it.kind == another }
        kind = another
        sent = false
        chosen.clear()
        (options.firstOrNull { it.recommended } ?: options.firstOrNull())?.let { chosen.add(it.id) }
    }

    /** Picture of the link, kept while its options are in sight. It blocks the first time. */
    fun cover(found: Analysis): ImageBitmap? =
        cover?.takeIf { it.first == found.id }?.second ?: Engine.cover(found)?.also { cover = found.id to it }

    /** The site is giving the address of what is going to be seen. */
    var opening by mutableStateOf(false)
        private set

    /** Shows what the link has before downloading it: a picture over the main screen, and the rest in the player. */
    fun preview(context: Context) {
        val found = analysis ?: return
        if (found.preview == "image" || found.preview == "gif") {
            Overlays.current = Overlay.PICTURE
            return
        }
        if (opening || found.preview.isEmpty()) return
        opening = true
        thread(name = "preview") {
            val clip = runCatching { Engine.preview(found) }
            main.post {
                opening = false
                if (analysis !== found) return@post // another link is on the screen now
                clip.onSuccess { PlayerActivity.show(context, it) }.onFailure { context.toast("No se pudo abrir la vista previa.") }
            }
        }
    }

    /** Queue the marked options. */
    fun download(context: Context) {
        val found = analysis ?: return
        found.choices.filter { it.id in chosen }.forEach {
            Downloads.add(context, Job(found.url, it.id, found))
        }
        sent = true
    }
}

private val LINK = Regex("""https?://\S+""", RegexOption.IGNORE_CASE)

/** Links inside a text; apps usually share them with a sentence around. */
fun findLinks(text: String): List<String> =
    LINK.findAll(text).map { it.value.trimEnd('.', ',', ';', ')', ']', '"', '\'', '»', '>') }.distinct().toList()

/** List of the screens that is kept in a file, newest first. */
open class StoredList<T>(
    private val name: String, private val limit: Int, private val read: (JSONObject) -> T, private val write: (T) -> JSONObject,
) {
    val entries = mutableStateListOf<T>()
    private lateinit var file: File
    private val saveLock = Any()
    private val saveGen = AtomicInteger()

    fun load(context: Context) {
        file = File(context.filesDir, name)
        entries.clear()
        runCatching { JSONArray(file.readText()).objects().mapTo(entries, read) }
    }

    protected fun currentSaveGen() = saveGen.get()

    protected fun put(added: List<T>) {
        entries.addAll(0, added)
        while (entries.size > limit) entries.removeAt(entries.lastIndex)
        save()
    }

    protected fun drop(test: (T) -> Boolean) {
        if (entries.removeAll(test)) save()
    }

    protected fun writeSnapshot(snapshot: List<T>, expectedGen: Int? = null) {
        if (!::file.isInitialized) return
        val data = JSONArray()
        snapshot.forEach { data.put(write(it)) }
        val text = data.toString()
        synchronized(saveLock) {
            if (expectedGen != null && expectedGen != saveGen.get()) return
            runCatching {
                val tmp = File(file.parentFile, "${file.name}.tmp")
                tmp.writeText(text)
                if (!tmp.renameTo(file)) {
                    file.writeText(text)
                    tmp.delete()
                }
            }
        }
    }

    private fun save() {
        val gen = saveGen.incrementAndGet()
        writeSnapshot(entries.toList(), gen)
    }
}

/** Finished downloads. */
object History : StoredList<History.Entry>(
    "history.json", 200,
    {
        Entry(
            it.getString("title"), it.getString("uri"), it.getString("mime"), it.getLong("size"), it.getLong("time"),
            it.optString("site"), it.optLong("duration", 0L), it.optString("artist"),
        )
    },
    {
        JSONObject().put("title", it.title).put("uri", it.uri).put("mime", it.mime).put("size", it.size).put("time", it.time).apply {
            if (it.site.isNotEmpty()) put("site", it.site)
            if (it.duration != 0L) put("duration", it.duration)
            if (it.artist.isNotEmpty()) put("artist", it.artist)
        }
    },
) {
    /** Optional fields default cleanly so older histories stay readable and newer ones do not break older versions. */
    data class Entry(
        val title: String, val uri: String, val mime: String, val size: Long, val time: Long,
        val site: String = "", val duration: Long = 0L, val artist: String = "",
    )

    private var gone by mutableStateOf(emptySet<String>())
    private val metaMain = Handler(Looper.getMainLooper())
    private val metaWriter = Executors.newSingleThreadExecutor()
    private var metaDirty = false
    private val writeMetaTask = Runnable { flushMeta() }

    /** The ones whose file is still in the gallery. */
    val present get() = entries.filter { it.uri !in gone }

    /** Looks for the files that were deleted in the gallery. Not for the main thread. */
    fun check(context: Context) {
        val known = entries.map { it.uri }
        val ids = Gallery.ids(context) ?: return
        gone = known.filter { Uri.parse(it).lastPathSegment?.toLongOrNull() !in ids }.toSet()
    }

    fun add(saved: List<SavedFile>, site: String = "", meta: Map<Uri, Pair<Long, String>> = emptyMap()) = put(
        saved.map {
            val (duration, artist) = meta[it.uri] ?: (0L to "")
            Entry(it.name, it.uri.toString(), it.mime, it.size, System.currentTimeMillis(), site, duration, artist)
        },
    )

    fun remove(uri: String) = drop { it.uri == uri }

    /** Updates cached media metadata on the main thread and writes once after scrolling settles. */
    fun updateMeta(uri: String, duration: Long, artist: String) {
        val index = entries.indexOfFirst { it.uri == uri }
        if (index < 0) return
        val current = entries[index]
        val nextDuration = if (duration != 0L) duration else current.duration
        val nextArtist = artist.ifEmpty { current.artist }
        if (current.duration == nextDuration && current.artist == nextArtist) return
        entries[index] = current.copy(duration = nextDuration, artist = nextArtist)
        metaDirty = true
        metaMain.removeCallbacks(writeMetaTask)
        metaMain.postDelayed(writeMetaTask, 400L)
    }

    /** Persists pending metadata updates immediately on a background thread. */
    fun flushMeta() {
        if (!metaDirty) return
        metaDirty = false
        metaMain.removeCallbacks(writeMetaTask)
        val snapshot = entries.toList()
        val gen = currentSaveGen()
        metaWriter.execute { writeSnapshot(snapshot, gen) }
    }
}

/** Downloads that failed, one per link: the reason can be read later and they can be tried again. */
object Failures : StoredList<Failures.Entry>(
    "failures.json", 20,
    {
        Entry(
            it.getString("url"), it.getString("preset"), it.optString("audio").ifEmpty { null },
            it.getString("title"), it.getString("error"), it.getBoolean("login"),
        )
    },
    {
        JSONObject().put("url", it.url).put("preset", it.preset).put("audio", it.audio.orEmpty())
            .put("title", it.title).put("error", it.error).put("login", it.login)
    },
) {
    data class Entry(val url: String, val preset: String, val audio: String?, val title: String, val error: String, val login: Boolean)

    fun add(job: Job) {
        remove(job.url)
        put(listOf(Entry(job.url, job.preset, job.audio, job.title, job.error, job.needsLogin)))
    }

    fun remove(url: String) = drop { it.url == url }
}
