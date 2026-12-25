package com.descargador

import android.annotation.SuppressLint
import android.content.Context
import android.net.Uri
import android.os.Build
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.graphics.ImageBitmap
import com.chaquo.python.PyObject
import com.chaquo.python.Python
import com.chaquo.python.android.AndroidPlatform
import org.json.JSONArray
import org.json.JSONObject
import java.util.concurrent.CompletableFuture
import java.util.concurrent.ExecutionException
import java.util.concurrent.atomic.AtomicBoolean
import java.util.concurrent.atomic.AtomicInteger
import kotlin.concurrent.thread

data class Choice(
    val id: String, val kind: String, val label: String, val detail: String,
    val target: String, val recommended: Boolean, val side: Int,
) {
    /** Its name when its type is already in sight: "1080p", not "Video MP4 · 1080p". */
    val short: String
        get() = when (kind) {
            "video" -> label.substringAfter(" · ")
            "audio" -> label.removePrefix("Solo audio ").removePrefix("Audio ").removePrefix("Toda la lista en audio ")
            else -> label
        }.replaceFirstChar(Char::uppercase)

    /** The size, or what is known without it: the resolution is already in the name. */
    val about: String
        get() {
            val text = detail.substringAfter("~").let { if (side > 0) it.substringBefore(" · ") else it }
            return listOf(text, if (recommended) "Recomendada" else "").filter(String::isNotEmpty).joinToString("  ·  ")
        }
}

/** [preview] is what can be seen before downloading it: "video", "audio", "loop", "image", "gif" or nothing. */
data class Analysis(
    val id: Int, val url: String, val site: String, val title: String,
    val files: Int, val playlist: Boolean, val preview: String, val choices: List<Choice>,
) {
    val recommended get() = choices.firstOrNull { it.recommended } ?: choices.first()

    /** Highest video whose shorter side fits in [side]. */
    fun upTo(side: Int): Choice? = choices.filter { it.side in 1..side }.maxByOrNull { it.side }

    /** Choice for a shared link: "best", "mp3", "gif", "image", "720" or the id of a choice. */
    fun pick(preset: String, limit: Int): Choice? = when (preset) {
        "best" -> recommended.let { if (limit > 0 && it.side > limit) upTo(limit) ?: it else it }
        "mp3" -> choices.firstOrNull { it.target == "mp3" }
        "gif" -> choices.firstOrNull { it.kind == "gif" }
        "image" -> choices.firstOrNull { it.kind == "image" }
        "720" -> upTo(720)
        else -> choices.firstOrNull { it.id == preset }
    }
}

class EngineError(message: String, val login: Boolean = false) : Exception(message)

class Outcome(val files: List<String>, val error: String, val cancelled: Boolean)

/** Called from Python while a file is downloaded; unknown numbers are negative. */
class ProgressListener(
    private val report: (status: String, percent: Double, speed: Double, eta: Double, index: Int, total: Int) -> Unit,
) {
    fun onProgress(status: String, percent: Double, speed: Double, eta: Double, index: Int, total: Int) =
        report(status, percent, speed, eta, index, total)
}

/** Called from Python while a link is analysed and it takes longer than usual. */
class NoticeListener(private val report: (String) -> Unit) {
    fun onNotice(text: String) = report(text)
}

/** Length of the video, as in "3:24"; empty for a gallery. */
val Analysis.duration
    get() = choices.firstNotNullOfOrNull { it.detail.substringAfterLast(" · ").takeIf { part -> ':' in part } }.orEmpty()

/**
 * The Python engine of the desktop program. It starts with the first thing that needs it and not with
 * the app: it takes 50 MB. Every call blocks: never use it on the main thread.
 */
@SuppressLint("StaticFieldLeak") // it is the application, which lives as long as this object
object Engine {
    private lateinit var app: Context
    private val started = AtomicBoolean()
    private val boot = CompletableFuture<PyObject>()
    private val calls = AtomicInteger()

    /** Python is still working, so the app cannot leave. */
    val busy get() = calls.get() > 0

    var ready by mutableStateOf(false)
        private set

    fun prepare(context: Context) {
        app = context.applicationContext
    }

    private fun start() {
        if (!started.compareAndSet(false, true)) return
        thread(name = "engine") {
            try {
                if (!Python.isStarted()) Python.start(AndroidPlatform(app))
                val bridge = Python.getInstance().getModule("bridge")
                // Heads the record, so a copy of it says which version and phone it comes from.
                val about = "Yoink ${BuildConfig.VERSION_NAME} · ${Build.MANUFACTURER} ${Build.MODEL} · Android ${Build.VERSION.RELEASE}"
                val versions = bridge.callAttr(
                    "setup", app.filesDir.path, app.applicationInfo.nativeLibraryDir, app.cacheDir.path, about,
                ).toString()
                Settings.engine = JSONObject(versions).run { "${getString("yt-dlp")}-${getString("gallery-dl")}" }
                ready = true
                boot.complete(bridge)
            } catch (error: Throwable) {
                Journal.write(app, error)
                boot.completeExceptionally(error)
            }
        }
    }

    private fun bridge(): PyObject = try {
        start()
        boot.get()
    } catch (error: ExecutionException) {
        throw EngineError("El motor de descarga no pudo iniciar: ${error.cause?.message}")
    }

    private fun call(name: String, vararg arguments: Any): JSONObject {
        calls.incrementAndGet()
        try {
            return JSONObject(bridge().callAttr(name, *arguments).toString())
        } finally {
            calls.decrementAndGet()
            Rest.check()
        }
    }

    /** The app has its own words for the errors that a session solves. */
    private fun failure(data: JSONObject, url: String): EngineError {
        if (!data.optBoolean("login")) return EngineError(data.getString("error"))
        val text = when {
            Sessions.isOpen(url) -> "Tu sesión caducó o no tiene acceso a esto. Ciérrala y ábrela otra vez en Ajustes › Sesiones."
            data.optBoolean("blocked") -> "YouTube no deja pasar esta red ahora. Reintenta en un minuto, cambia de Wi‑Fi a datos o abre tu sesión en Ajustes."
            else -> "El sitio pide una sesión para ver esto. Ábrela en Ajustes › Sesiones."
        }
        return EngineError(text, true)
    }

    /** [job] is the number that [cancel] needs. */
    fun analyze(job: Int, url: String, cookies: String, playlist: Boolean, notice: (String) -> Unit): Analysis {
        val data = call("analyze", job, url, cookies, playlist, NoticeListener(notice))
        if (data.has("error")) throw failure(data, url)
        return Analysis(
            data.getInt("id"), data.getString("url"), data.getString("site"), data.getString("title"),
            data.getInt("files"), data.getBoolean("playlist"), data.getString("preview"),
            data.getJSONArray("choices").objects().map {
                Choice(
                    it.getString("id"), it.getString("kind"), it.getString("label"),
                    it.getString("detail"), it.getString("target"), it.getBoolean("recommended"),
                    it.getInt("side"),
                )
            },
        )
    }

    private fun bytes(name: String, analysis: Analysis): ByteArray? {
        calls.incrementAndGet()
        try {
            return bridge().callAttr(name, analysis.id).toJava(ByteArray::class.java).takeIf { it.isNotEmpty() }
        } catch (_: Exception) {
            return null
        } finally {
            calls.decrementAndGet()
            Rest.check()
        }
    }

    /** Small picture of what the link has, or null. It blocks. */
    fun cover(analysis: Analysis): ImageBitmap? = bytes("cover", analysis)?.let { Pictures.small(it, 420) }

    /** The picture or the GIF of a link as it is, or null. It blocks. */
    fun picture(analysis: Analysis): ByteArray? = bytes("picture", analysis)

    /** What a link has, for the player. It blocks. */
    fun preview(analysis: Analysis): Clip {
        val data = call("preview", analysis.id)
        val headers = data.getJSONObject("headers")
        return Clip(
            analysis.title, Uri.parse(data.getString("url")), "", analysis.preview,
            headers.keys().asSequence().associateWith(headers::getString), analysis.url, analysis.site,
        )
    }

    fun download(
        job: Int, analysis: Analysis, choice: String, folder: String, options: JSONObject, listener: ProgressListener,
    ): Outcome {
        val data = call("download", job, analysis.id, choice, folder, options.toString(), listener)
        val files = data.getJSONArray("files")
        if (files.length() == 0 && data.optBoolean("login")) throw failure(data, analysis.url)
        return Outcome(
            List(files.length()) { files.getString(it) }, data.optString("error"), data.optBoolean("cancelled"),
        )
    }

    fun cancel(job: Int) {
        if (boot.isDone && !boot.isCompletedExceptionally) bridge().callAttr("cancel", job)
    }

    /**
     * Message for the user after looking for newer extractors, and whether a restart is needed to use them. If nobody
     * asked ([automatic]) it leaves out the ones published today; the app uses them the next time it is opened.
     */
    fun update(automatic: Boolean = false): Pair<String, Boolean> {
        val data = call("update", automatic)
        val version = data.getString("version")
        return when {
            data.has("error") -> data.getString("error") to false
            data.getBoolean("changed") -> {
                Settings.engine = data.getString("name")
                "Motor actualizado a $version." to true
            }
            else -> "Motor al día ($version)." to false
        }
    }
}

fun JSONArray.objects(): List<JSONObject> = List(length()) { getJSONObject(it) }
