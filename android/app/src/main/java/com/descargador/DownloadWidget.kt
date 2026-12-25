package com.descargador

import android.app.PendingIntent
import android.appwidget.AppWidgetManager
import android.appwidget.AppWidgetProvider
import android.appwidget.AppWidgetProviderInfo
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.content.res.Configuration
import android.graphics.RectF
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.SystemClock
import android.widget.FrameLayout
import android.widget.RemoteViews
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.produceState
import androidx.compose.ui.Modifier
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.viewinterop.AndroidView
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import java.util.concurrent.Executors
import java.util.concurrent.atomic.AtomicInteger
import kotlin.math.min

/** Widget of the home screen: the character, what is being downloaded and a button for the copied link. */
open class DownloadWidget : AppWidgetProvider() {
    override fun onUpdate(context: Context, manager: AppWidgetManager, ids: IntArray) = paint(context, ids)

    override fun onAppWidgetOptionsChanged(context: Context, manager: AppWidgetManager, id: Int, options: Bundle) {
        val (width, height) = size(context, options)
        Journal.write(context, "widget de $width x $height dp")
        paint(context, intArrayOf(id))
    }

    /** The system waits for the picture, so the process is not stopped before it is ready. */
    private fun paint(context: Context, ids: IntArray) {
        val pending = goAsync()
        later {
            History.check(context)
            Settings.widgetScene = ""
            ids.forEach { draw(context, it) }
            pending.finish()
        }
        Rest.check()
    }

    companion object {
        const val WIDE = 340f
        const val HIGH = 178f
        private val painter = Executors.newSingleThreadExecutor()
        private val drawings = AtomicInteger()

        /** There are pictures that have not reached the launcher yet. */
        val busy get() = drawings.get() > 0

        private fun later(work: () -> Unit) {
            drawings.incrementAndGet()
            painter.execute {
                try { work() } finally { drawings.decrementAndGet() }
            }
        }

        private val kinds = listOf(DownloadWidget::class.java, SmallWidget::class.java)

        @Volatile private var last = 0L

        private fun all(context: Context): List<Int> {
            val manager = AppWidgetManager.getInstance(context) ?: return emptyList()
            return kinds.flatMap { manager.getAppWidgetIds(ComponentName(context, it)).toList() }
        }

        /** Draws every widget again after another edition, a download that ended or files that were deleted. */
        fun refresh(context: Context) {
            val app = context.applicationContext
            later {
                History.check(app)
                val manager = AppWidgetManager.getInstance(app)
                val sizes = all(app).associateWith { size(app, manager.getAppWidgetOptions(it)) }
                val scene = "${Settings.edition} ${BuildConfig.VERSION_NAME} $sizes ${History.present.firstOrNull()?.uri} ${state()}"
                if (sizes.isNotEmpty() && scene != Settings.widgetScene) {
                    sizes.keys.forEach { draw(app, it) }
                    Settings.widgetScene = scene
                }
                suggest(app)
            }
        }

        /** Changes the text and the bar during a download, at most once per second unless it is [important]. */
        fun progress(context: Context, important: Boolean) {
            val now = SystemClock.elapsedRealtime()
            if (!important && now - last < 1000) return
            last = now
            val app = context.applicationContext
            later {
                runCatching {
                    for (id in all(app)) {
                        Settings.widgetScene = ""
                        val views = RemoteViews(app.packageName, R.layout.widget)
                        views.status(app, plan(app, id), state())
                        AppWidgetManager.getInstance(app).partiallyUpdateAppWidget(id, views)
                    }
                }.onFailure { Journal.write(app, it) }
            }
        }

        private fun draw(context: Context, id: Int) {
            runCatching { AppWidgetManager.getInstance(context).updateAppWidget(id, views(context, plan(context, id))) }
                .onFailure { Journal.write(context, it) }
        }

        /** The menu of widgets shows the chosen edition. Android 15 allows it, a few times per hour. */
        private fun suggest(context: Context) {
            val sample = "${Settings.edition} ${BuildConfig.VERSION_NAME}"
            val hour = (System.currentTimeMillis() / 3_600_000).toInt()
            if (Build.VERSION.SDK_INT < 35 || Settings.widgetSample == sample || Settings.widgetTried == hour) return
            Settings.widgetTried = hour
            runCatching {
                val shown = kinds.zip(listOf(WIDE, HIGH)).map { (kind, width) ->
                    val plan = WidgetPlan(edition(Settings.edition), width, HIGH, context.resources.displayMetrics.density)
                    AppWidgetManager.getInstance(context).setWidgetPreview(
                        ComponentName(context, kind), AppWidgetProviderInfo.WIDGET_CATEGORY_HOME_SCREEN, views(context, plan, true),
                    )
                }
                if (shown.all { it }) Settings.widgetSample = sample
            }.onFailure { Journal.write(context, it) }
        }

        /** Size in dp; a launcher gives the ones of both orientations together. */
        private fun size(context: Context, options: Bundle): Pair<Int, Int> {
            val upright = context.resources.configuration.orientation != Configuration.ORIENTATION_LANDSCAPE
            return options.getInt(if (upright) AppWidgetManager.OPTION_APPWIDGET_MIN_WIDTH else AppWidgetManager.OPTION_APPWIDGET_MAX_WIDTH) to
                options.getInt(if (upright) AppWidgetManager.OPTION_APPWIDGET_MAX_HEIGHT else AppWidgetManager.OPTION_APPWIDGET_MIN_HEIGHT)
        }

        private fun plan(context: Context, id: Int): WidgetPlan {
            val manager = AppWidgetManager.getInstance(context)
            val (width, height) = size(context, manager.getAppWidgetOptions(id))
            val usual = if (manager.getAppWidgetInfo(id)?.provider?.className == SmallWidget::class.java.name) HIGH else WIDE
            return WidgetPlan(
                edition(Settings.edition), if (width > 0) width.toFloat() else usual, if (height > 0) height.toFloat() else HIGH,
                context.resources.displayMetrics.density,
            )
        }

        private fun idle(last: String?) =
            WidgetState("Copia un link", last?.let { "Último: $it" } ?: "y elige formato y calidad", "Copia un link y toca:")

        private fun state(): WidgetState {
            val jobs = Downloads.jobs.toList()
            val saved = History.present
            // A finished download no longer counts when its files were deleted.
            fun Job.kept() = phase != Phase.DONE || files.any { file -> saved.any { it.uri == file.uri.toString() } }
            val job = jobs.lastOrNull { it.phase.active } ?: jobs.lastOrNull()?.takeIf { it.kept() }
            return when (job?.phase) {
                null, Phase.CANCELLED -> idle(saved.firstOrNull()?.title)
                Phase.DONE -> WidgetState(job.title, "Listo: ya está en tu galería", "Listo: ${job.title}", tone = WidgetState.Tone.SUCCESS)
                Phase.FAILED -> WidgetState(job.title, "No se pudo: toca para ver por qué", "No se pudo bajar", tone = WidgetState.Tone.ERROR)
                else -> {
                    val percent = if (job.percent >= 0) "${job.percent.toInt()} %" else null
                    WidgetState(
                        job.title, listOfNotNull(percent, job.status).distinct().joinToString(" · "),
                        listOfNotNull(percent, job.title).joinToString(" · "), job.percent,
                    )
                }
            }
        }

        /** [sample] leaves out the files of this phone. */
        fun views(context: Context, plan: WidgetPlan, sample: Boolean = false): RemoteViews {
            val file = if (sample) null else History.present.firstOrNull()
            val views = context.layout(R.layout.widget)
            views.setImageViewBitmap(R.id.scene, WidgetArt.scene(context, plan, file != null))
            views.setOnClickPendingIntent(android.R.id.background, open(context, null))
            views.removeAllViews(R.id.parts)
            val figure = context.resources.getIdentifier("figure_${plan.edition.key}", "layout", context.packageName)
            views.place(context, plan, plan.figure, context.layout(figure))
            plan.status?.let { views.place(context, plan, it, context.layout(R.layout.widget_status)) }
            views.status(context, plan, if (sample) idle(null) else state())
            val (main, second) = plan.buttons(file != null)
            views.touch(context, plan, main, "Pegar link", paste(context))
            if (second != null && file != null) {
                val intent = Gallery.showIntent(context, Uri.parse(file.uri), file.mime, file.title)
                views.touch(context, plan, second, "Ver la última descarga", PendingIntent.getActivity(context, 3, intent, FLAGS))
            }
            return views
        }

        private fun Context.layout(id: Int) = RemoteViews(packageName, id)

        /** Text and progress; it changes alone during a download. */
        private fun RemoteViews.status(context: Context, plan: WidgetPlan, state: WidgetState) {
            val picture = WidgetArt.status(context, plan, state) ?: return
            setImageViewBitmap(R.id.status, picture)
            setContentDescription(R.id.status, "${state.title}. ${state.line}")
            val listed = state.percent != null || state.tone != WidgetState.Tone.QUIET
            setOnClickPendingIntent(R.id.status, open(context, if (listed) MainActivity.ACTION_DOWNLOADS else null))
        }

        /** The area that answers to the finger is bigger than the drawn button. */
        private fun RemoteViews.touch(context: Context, plan: WidgetPlan, button: RectF, label: String, action: PendingIntent) {
            val area = context.layout(R.layout.widget_touch)
            area.setContentDescription(R.id.touch, label)
            area.setOnClickPendingIntent(R.id.touch, action)
            place(context, plan, RectF(button.left - 4, button.top - 6, button.right + 4, button.bottom + 14), area)
        }

        /**
         * Adds [content] at its place. The measures are fractions of the widget and not pixels, because the
         * size that a launcher reports is not always the real one. A child of weight 1 gets 1 / sum of its parent.
         */
        private fun RemoteViews.place(context: Context, plan: WidgetPlan, area: RectF, content: RemoteViews) {
            val right = min(area.right, plan.w)
            val bottom = min(area.bottom, plan.h)
            val holder = context.layout(R.layout.widget_place)
            holder.setFloat(R.id.to_right, "setWeightSum", plan.w / right)
            holder.setFloat(R.id.to_left, "setWeightSum", right / (right - area.left))
            holder.setFloat(R.id.to_bottom, "setWeightSum", plan.h / bottom)
            holder.setFloat(R.id.to_top, "setWeightSum", bottom / (bottom - area.top))
            holder.addView(R.id.content, content)
            addView(R.id.parts, holder)
        }

        private const val FLAGS = PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT

        private fun open(context: Context, action: String?) = PendingIntent.getActivity(
            context, 1, Intent(context, MainActivity::class.java).setAction(action).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK), FLAGS,
        )

        private fun paste(context: Context) = PendingIntent.getActivity(
            context, 2,
            Intent(context, ShareActivity::class.java).setAction(MainActivity.ACTION_PASTE)
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TASK),
            FLAGS,
        )

        /** Asks the launcher to add it; false when it does not know how. */
        fun pin(context: Context, small: Boolean): Boolean {
            val manager = AppWidgetManager.getInstance(context)
            return manager.isRequestPinAppWidgetSupported &&
                manager.requestPinAppWidget(ComponentName(context, kinds[if (small) 1 else 0]), null, null)
        }
    }
}

/** The same widget in half the width; the menu of the launcher offers both. */
class SmallWidget : DownloadWidget()

/** The widget as the launcher shows it, drawn with the same views. */
@Composable
fun WidgetPreview(small: Boolean, modifier: Modifier = Modifier) {
    val context = LocalContext.current
    val density = LocalDensity.current.density
    val edition = LocalEdition.current
    val shape = (if (small) DownloadWidget.HIGH else DownloadWidget.WIDE) / DownloadWidget.HIGH
    BoxWithConstraints(modifier.fillMaxWidth().aspectRatio(shape)) {
        val width = maxWidth.value
        val views by produceState<RemoteViews?>(null, edition.key, width) {
            value = withContext(Dispatchers.Default) {
                runCatching { DownloadWidget.views(context, WidgetPlan(edition, width, width / shape, density)) }
                    .onFailure { Journal.write(context, it) }.getOrNull()
            }
        }
        views?.let { ready ->
            AndroidView(::FrameLayout, Modifier.fillMaxSize(), update = {
                it.removeAllViews()
                it.addView(ready.apply(context, it))
            })
        }
        Box(Modifier.fillMaxSize().pointerInput(Unit) {}) // it is only a sample
    }
}
