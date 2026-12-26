package com.descargador

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.graphics.drawable.Icon
import android.net.Uri
import android.os.IBinder
import android.os.PowerManager
import androidx.compose.ui.graphics.toArgb
import java.io.File
import java.util.Locale
import java.util.concurrent.Executors
import java.util.concurrent.atomic.AtomicInteger

/** Keeps the downloads alive when the app is not on screen. */
class DownloadService : Service() {
    private val pool = Executors.newFixedThreadPool(2)
    private val pending = AtomicInteger()
    private val manager by lazy { getSystemService(NotificationManager::class.java) }
    private lateinit var lock: PowerManager.WakeLock
    private var lastNotice = 0L
    private var portrait: Pair<String, Icon>? = null

    @Volatile private var lastStart = 0

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onCreate() {
        super.onCreate()
        manager.createNotificationChannel(
            NotificationChannel(PROGRESS, "Descargas en curso", NotificationManager.IMPORTANCE_LOW)
        )
        manager.createNotificationChannel(
            NotificationChannel(READY, "Descargas terminadas", NotificationManager.IMPORTANCE_HIGH)
                .apply { setSound(null, null); enableVibration(false) }
        )
        lock = getSystemService(PowerManager::class.java)
            .newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "yoink:download").apply { setReferenceCounted(false) }
        File(cacheDir, "jobs").deleteRecursively() // what was half done when the app was closed
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        lastStart = startId
        when (intent?.action) {
            ACTION_CANCEL -> Downloads.find(intent.getIntExtra(ID, 0))?.let(Downloads::cancel)
            ACTION_DELETE -> {
                intent.getStringArrayListExtra(URIS)?.forEach { Gallery.delete(this, Uri.parse(it)) }
                manager.cancel(intent.getIntExtra(NOTICE, 0))
            }
            else -> {
                val job = intent?.let { Downloads.find(it.getIntExtra(ID, 0)) }
                pending.incrementAndGet()
                startForeground(ONGOING, progressNotice(job), ServiceInfo.FOREGROUND_SERVICE_TYPE_DATA_SYNC)
                lock.acquire(6 * 60 * 60 * 1000L)
                pool.execute {
                    if (job != null) work(job)
                    pending.decrementAndGet()
                    stopIfIdle()
                }
            }
        }
        stopIfIdle()
        return START_NOT_STICKY
    }

    private fun stopIfIdle() {
        if (pending.get() > 0) return
        if (lock.isHeld) lock.release()
        stopForeground(STOP_FOREGROUND_REMOVE)
        stopSelf(lastStart) // ignored if another download has just been requested
    }

    /** Android 15 limits how long this kind of service can run. */
    override fun onTimeout(startId: Int, fgsType: Int) {
        Downloads.active.forEach(Downloads::cancel)
        stopForeground(STOP_FOREGROUND_REMOVE)
        stopSelf()
    }

    override fun onDestroy() {
        if (lock.isHeld) lock.release()
        pool.shutdown()
        super.onDestroy()
        Rest.check()
    }

    // --- Work ---

    private fun work(job: Job) {
        val folder = File(cacheDir, "jobs/${job.id}")
        try {
            if (!job.phase.active) return
            val meta = HashMap<Uri, Pair<Long, String>>()
            val saved = if (job.shared != null) {
                job.phase = Phase.SAVING
                val file = Gallery.publish(this, job.shared)
                meta[file.uri] = DownloadMedia.probeUri(this, file.uri, file.mime)
                listOf(file)
            } else fetch(job, folder, meta)
            if (saved != null) {
                job.files = saved
                History.add(saved, job.analysis?.site.orEmpty(), meta)
                Failures.remove(job.url)
                job.phase = Phase.DONE
            }
        } catch (error: Throwable) {
            Journal.write(this, error)
            job.needsLogin = (error as? EngineError)?.login == true
            job.error = error.message ?: "La descarga falló."
            if (job.phase.active) {
                job.phase = Phase.FAILED
                Failures.add(job)
            }
        } finally {
            folder.deleteRecursively()
            finishedNotice(job)
            Downloads.finished(job)
            DownloadWidget.refresh(this)
        }
    }

    /** Null when the user cancelled it. */
    private fun fetch(job: Job, folder: File, meta: MutableMap<Uri, Pair<Long, String>>): List<SavedFile>? {
        fun step(phase: Phase): Boolean {
            if (!job.phase.active) return false
            job.phase = phase
            notifyProgress(job, true)
            return true
        }
        if (job.analysis == null) {
            if (!step(Phase.ANALYZING)) return null
            job.analysis = Engine.analyze(job.id, job.url, Settings.cookies, Settings.playlist) {
                job.detail = it
                notifyProgress(job, true)
            }
            job.detail = ""
        }
        val analysis = job.analysis!!
        val choice = analysis.pick(job.preset, Settings.shareLimit)
            ?: throw EngineError("Este link no se puede bajar en ese formato.")
        job.choice = choice
        if (!step(Phase.DOWNLOADING)) return null
        folder.mkdirs()
        val listener = ProgressListener { status, percent, speed, eta, index, total ->
            if (job.phase.active) {
                job.phase = if (status == "postprocessing") Phase.CONVERTING else Phase.DOWNLOADING
                job.percent = if (percent < 0) -1f else ((index - 1 + percent / 100) / total * 100).toFloat()
                job.detail = listOfNotNull(
                    if (total > 1) "$index de $total" else null,
                    if (speed > 0) formatSize(speed.toLong()) + "/s" else null,
                    if (eta >= 1) "faltan " + formatTime(eta.toInt()) else null,
                ).joinToString(" · ")
                notifyProgress(job, false)
            }
        }
        val result = Engine.download(job.id, analysis, choice.id, folder.path, Settings.engineOptions(job.audio), listener)
        if (result.cancelled || !job.phase.active) {
            job.phase = Phase.CANCELLED
            return null
        }
        if (result.files.isEmpty()) throw EngineError(result.error.ifEmpty { "No se generó ningún archivo." })
        step(Phase.SAVING)
        job.error = result.error // some files of a gallery may have failed
        return result.files.map { path ->
            val file = File(path)
            val published = Gallery.publish(this, file, file.parentFile!!.relativeTo(folder).path)
            val probed = DownloadMedia.probeFile(file, published.mime)
            if (probed.first != 0L || probed.second.isNotEmpty()) meta[published.uri] = probed
            published
        }
    }

    // --- Notifications ---

    private fun notice(channel: String): Notification.Builder {
        val edition = edition(Settings.edition)
        return Notification.Builder(this, channel)
            .setSmallIcon(R.drawable.ic_down)
            .setColor(edition.accent.toArgb())
            .setLargeIcon(portrait(edition))
    }

    /** Drawn once: a download changes its notification every second. */
    private fun portrait(edition: Edition): Icon = portrait?.takeIf { it.first == edition.key }?.second
        ?: Icon.createWithBitmap(Pictures.avatar(this, edition, 192)).also { portrait = edition.key to it }

    private fun open(action: String? = null) = PendingIntent.getActivity(
        this, 0, Intent(this, MainActivity::class.java).setAction(action), PendingIntent.FLAG_IMMUTABLE,
    )

    private fun progressNotice(job: Job?): Notification {
        val others = Downloads.active.size - 1
        val builder = notice(PROGRESS)
            .setContentTitle(job?.title ?: "Descargando")
            .setContentText(job?.status.orEmpty() + if (others > 0) " · $others más" else "")
            .setProgress(100, job?.percent?.toInt()?.coerceAtLeast(0) ?: 0, job == null || job.percent < 0)
            .setOngoing(true).setOnlyAlertOnce(true).setContentIntent(open())
        if (job != null) {
            val cancel = Intent(this, DownloadService::class.java).setAction(ACTION_CANCEL).putExtra(ID, job.id)
            builder.addAction(action("Cancelar", PendingIntent.getService(this, job.id, cancel, FLAGS)))
        }
        return builder.build()
    }

    private fun notifyProgress(job: Job, now: Boolean) {
        DownloadWidget.progress(this, now)
        val time = System.currentTimeMillis()
        if (!now && time - lastNotice < 1000) return
        lastNotice = time
        manager.notify(ONGOING, progressNotice(job))
    }

    private fun finishedNotice(job: Job) {
        val number = 1000 + job.id
        if (job.phase == Phase.FAILED) {
            manager.notify(number, notice(READY).setContentTitle("No se pudo descargar").setContentText(job.error)
                .setStyle(Notification.BigTextStyle().bigText(job.error))
                .setContentIntent(open(MainActivity.ACTION_DOWNLOADS)).setAutoCancel(true).build())
            return
        }
        val first = job.files.firstOrNull() ?: return
        val detail = if (job.files.size > 1) "${job.files.size} archivos · ${job.title}"
        else "${first.name} · ${formatSize(first.size)}"
        val view = PendingIntent.getActivity(this, number, Gallery.showIntent(this, first.uri, first.mime, first.name), FLAGS)
        val uris = job.files.map { it.uri }
        val mime = if (job.files.all { it.mime == first.mime }) first.mime else first.mime.substringBefore('/') + "/*"
        val share = PendingIntent.getActivity(this, number + 100_000, Gallery.shareIntent(uris, mime), FLAGS)
        val delete = Intent(this, DownloadService::class.java).setAction(ACTION_DELETE)
            .putStringArrayListExtra(URIS, ArrayList(uris.map(Uri::toString))).putExtra(NOTICE, number)
        manager.notify(number, notice(READY).setContentTitle("Listo: ya está en tu galería").setContentText(detail)
            .setContentIntent(view).setAutoCancel(true)
            .addAction(action("Ver", view)).addAction(action("Compartir", share))
            .addAction(action("Borrar", PendingIntent.getService(this, number, delete, FLAGS)))
            .build())
    }

    private fun action(label: String, intent: PendingIntent) =
        Notification.Action.Builder(Icon.createWithResource(this, R.drawable.ic_down), label, intent).build()

    companion object {
        private const val PROGRESS = "progress"
        private const val READY = "ready"
        private const val ONGOING = 1
        private const val ID = "id"
        private const val URIS = "uris"
        private const val NOTICE = "notice"
        private const val ACTION_CANCEL = "cancel"
        private const val ACTION_DELETE = "delete"
        private const val FLAGS = PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT

        fun start(context: Context, job: Int) {
            context.startForegroundService(Intent(context, DownloadService::class.java).putExtra(ID, job))
        }
    }
}

fun formatSize(bytes: Long): String = when {
    bytes >= 1L shl 30 -> "%.1f GB".format(Locale.US, bytes / (1L shl 30).toDouble())
    bytes >= 1L shl 20 -> "%.1f MB".format(Locale.US, bytes / (1L shl 20).toDouble())
    else -> "${maxOf(1, bytes / 1024)} KB"
}

fun formatTime(seconds: Int): String =
    if (seconds < 60) "$seconds s" else if (seconds < 3600) "${seconds / 60} min" else "${seconds / 3600} h"
