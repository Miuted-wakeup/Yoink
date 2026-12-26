package com.descargador

import android.content.Context
import android.content.Intent
import android.net.ConnectivityManager
import android.net.Uri
import android.os.Handler
import android.os.Looper
import java.io.IOException
import java.net.HttpURLConnection
import java.net.URL
import java.util.concurrent.atomic.AtomicBoolean
import kotlin.concurrent.thread

/**
 * The extractors change by themselves, and the app says when the repository has a new version of it.
 *
 * It looks once a day at most, and only with the app in front. The questions are three requests of 5 KB; Python only
 * starts if there is something to download, and that waits for a network without a limit of data.
 */
object Updates {
    private const val REPOSITORY = "Miuted-wakeup/Yoink"
    private const val DAY = 24
    private const val SOON = 4000L // the screen, or the link that was shared, goes first
    private val main = Handler(Looper.getMainLooper())
    private val looking = AtomicBoolean()
    private val hour get() = (System.currentTimeMillis() / 3_600_000).toInt()

    val busy get() = looking.get()

    /** Version of the app newer than the installed one; empty if the last look found none. */
    val news get() = Settings.latest.takeIf { newer(it, BuildConfig.VERSION_NAME) }.orEmpty()

    /** The page of the last version, with its notes. */
    fun open(context: Context) = context.startActivity(
        Intent(Intent.ACTION_VIEW, Uri.parse("https://github.com/$REPOSITORY/releases/latest")).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK),
    )

    /** The release page of the installed version. */
    fun openChanges(context: Context) = context.startActivity(
        Intent(Intent.ACTION_VIEW, Uri.parse("https://github.com/$REPOSITORY/releases/tag/v${BuildConfig.VERSION_NAME}")).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK),
    )

    fun lookSoon(context: Context) {
        val app = context.applicationContext
        main.removeCallbacksAndMessages(null)
        if (Settings.autoUpdate && hour - Settings.looked !in 0 until DAY) main.postDelayed({ if (Rest.seen) lookAside(app) }, SOON)
    }

    private fun lookAside(app: Context) {
        if (!looking.compareAndSet(false, true)) return
        thread(name = "updates") {
            try {
                Settings.latest = last(REPOSITORY)
                val engine = Settings.engine
                val free = !app.getSystemService(ConnectivityManager::class.java).isActiveNetworkMetered
                if (engine.isNotEmpty() && free && (
                        newer(last("yt-dlp/yt-dlp"), engine.substringBefore('-')) ||
                            newer(last("mikf/gallery-dl"), engine.substringAfter('-', "")))
                ) Engine.update(automatic = true)
                Settings.looked = hour
            } catch (error: Exception) { // without connection, for example: again in an hour
                Settings.looked = hour - DAY + 1
            } finally {
                looking.set(false)
                Rest.check()
            }
        }
    }

    /** The same asked by the user: what to say and whether the app has to start again. It blocks. */
    fun look(): Pair<String, Boolean> {
        val (engine, changed) = Engine.update()
        val app = try {
            Settings.latest = last(REPOSITORY)
            Settings.looked = hour
            news.let { if (it.isEmpty()) "Yoink ${BuildConfig.VERSION_NAME} es la última versión." else "Ya está Yoink $it." }
        } catch (error: IOException) {
            "No se pudo consultar GitHub."
        }
        return "$engine $app" to changed
    }

    /**
     * Version of the last release of a repository: the address of "the last one" answers with the address of its tag,
     * without the limit of requests of the API.
     */
    private fun last(repository: String): String {
        val connection = URL("https://github.com/$repository/releases/latest").openConnection() as HttpURLConnection
        try {
            connection.requestMethod = "HEAD"
            connection.instanceFollowRedirects = false
            connection.connectTimeout = 15_000
            connection.readTimeout = 15_000
            val version = connection.getHeaderField("Location").orEmpty().substringAfterLast("/tag/", "").removePrefix("v")
            return version.ifEmpty { throw IOException("$repository: no release found") }
        } finally {
            connection.disconnect()
        }
    }

    internal fun newer(version: String, than: String): Boolean {
        val (one, other) = listOf(version, than).map { it.split('.').mapNotNull(String::toIntOrNull) }
        for (place in 0 until maxOf(one.size, other.size)) {
            val difference = one.getOrElse(place) { 0 } - other.getOrElse(place) { 0 }
            if (difference != 0) return difference > 0
        }
        return false
    }
}
