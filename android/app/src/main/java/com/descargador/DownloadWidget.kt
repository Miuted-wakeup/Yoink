package com.descargador

import android.app.PendingIntent
import android.appwidget.AppWidgetManager
import android.appwidget.AppWidgetProvider
import android.appwidget.AppWidgetProviderInfo
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.content.res.Configuration
import android.graphics.Bitmap
import android.graphics.RectF
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.SystemClock
import android.util.SizeF
import android.view.View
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
import java.util.concurrent.atomic.AtomicBoolean
import java.util.concurrent.atomic.AtomicInteger
import kotlin.math.max
import kotlin.math.min
import kotlin.math.roundToInt

/** Widget of the home screen: the character, what is being downloaded and a button for the copied link. */
open class DownloadWidget : AppWidgetProvider() {
    override fun onUpdate(context: Context, manager: AppWidgetManager, ids: IntArray) = paint(context, ids)

    override fun onAppWidgetOptionsChanged(context: Context, manager: AppWidgetManager, id: Int, options: Bundle) {
        val (width, height) = size(context, options)
        Journal.write(context, "widget de $width x $height dp")
        paint(context, intArrayOf(id), mapOf(id to options))
    }

    /** The system waits for the picture, so the process is not stopped before it is ready. */
    private fun paint(context: Context, ids: IntArray, passedOptions: Map<Int, Bundle> = emptyMap()) {
        val pending = goAsync()
        later {
            History.check(context)
            if (Downloads.active.isEmpty()) clearActiveCache()
            Settings.widgetScene = ""
            ids.forEach { draw(context, it, passedOptions[it]) }
            pending.finish()
        }
        Rest.check()
    }

    companion object {
        const val WIDE = 340f
        const val HIGH = 178f
        private const val PROGRESS_INTERVAL_MS = 2500L
        private const val LEGACY_PROGRESS_INTERVAL_MS = 1000L

        private data class Breakpoint(val key: SizeF, val w: Float, val h: Float, val maxScale: Float)
        private val BREAKPOINTS = listOf(
            Breakpoint(SizeF(100f, 50f), 120f, 67f, 1.5f),   // 2x1 small strip
            Breakpoint(SizeF(100f, 105f), 120f, 134f, 1.6f), // 2x2 small square
            Breakpoint(SizeF(100f, 198f), 125f, 225f, 1.4f), // 2x3 / 2x4 tall narrow
            Breakpoint(SizeF(100f, 300f), 120f, 380f, 1.25f), // 2x5 / 2x6 extreme tall narrow
            Breakpoint(SizeF(175f, 105f), 225f, 134f, 1.6f), // 3x2 compact wide
            Breakpoint(SizeF(220f, 50f), 300f, 68f, 1.5f),   // 4x1 / 5x1 wide strip
            Breakpoint(SizeF(250f, 105f), 320f, 134f, 1.7f), // 4x2 / 5x2 rectangular wide
            Breakpoint(SizeF(250f, 172f), 341f, 204f, 1.6f), // 4x3 / 5x3 & 4x2 large wide
            Breakpoint(SizeF(250f, 255f), 341f, 325f, 1.5f), // 4x4 / 5x4 / 5x5 huge square
        )

        private data class CacheKey(val editionKey: String, val density: Float, val lastUri: String?)
        private class SlotCache(
            val plan: WidgetPlan,
            val maxScale: Float,
            val scene: Bitmap,
            val mainRect: RectF,
            val mainBitmap: Bitmap,
            val secondRect: RectF?,
            val secondBitmap: Bitmap?,
        ) {
            fun recycle() {
                scene.recycle()
                mainBitmap.recycle()
                secondBitmap?.recycle()
            }
        }
        private class ActiveCache(
            val key: CacheKey,
            val frames: WidgetArt.FrameSet,
            val emblem: Pair<Bitmap, Pair<Float, Float>>?,
            val slots: Map<SizeF, SlotCache>,
            var mapRejected: Boolean = false,
        ) {
            fun recycle() {
                frames.recycle()
                emblem?.first?.recycle()
                slots.values.forEach { it.recycle() }
            }
        }

        private val painter = Executors.newSingleThreadExecutor()
        private val drawings = AtomicInteger()
        private val progressPending = AtomicBoolean()
        private var activeCache: ActiveCache? = null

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
        @Volatile private var lastPhase: Phase? = null
        @Volatile private var lastProgressKey = ""

        private fun clearActiveCache() {
            activeCache?.recycle()
            activeCache = null
        }

        private fun widgetLayout(key: String): Int = when (key) {
            "riyo" -> R.layout.widget_riyo
            "rebecca" -> R.layout.widget_rebecca
            "maka" -> R.layout.widget_maka
            "schooldays" -> R.layout.widget_schooldays
            "lain" -> R.layout.widget_lain
            else -> R.layout.widget_rias
        }

        private fun all(context: Context): List<Int> {
            val manager = AppWidgetManager.getInstance(context) ?: return emptyList()
            return kinds.flatMap { manager.getAppWidgetIds(ComponentName(context, it)).toList() }
        }

        /** Draws every widget again after another edition, a download that ended or files that were deleted. */
        fun refresh(context: Context) {
            val app = context.applicationContext
            later {
                History.check(app)
                if (Downloads.active.isEmpty()) {
                    clearActiveCache()
                    lastPhase = null
                    lastProgressKey = ""
                    last = 0L
                }
                val manager = AppWidgetManager.getInstance(app)
                val ids = all(app)
                val sizes = ids.associateWith { size(app, manager.getAppWidgetOptions(it)) }
                val current = state()
                val scene = "${Settings.edition} ${BuildConfig.VERSION_NAME} $sizes ${History.present.firstOrNull()?.uri} $current"
                if (sizes.isNotEmpty() && scene != Settings.widgetScene) {
                    drawAll(app, ids, current)
                    Settings.widgetScene = scene
                }
                suggest(app)
            }
        }

        /**
         * Updates the text and progress bar during a download.
         * On Android 12+ sends the full size map with `updateAppWidget()` reusing cached static art (scenes, frames,
         * emblem, buttons) so only the status bitmaps are redrawn; throttled unless [important] or the phase changed.
         * On Android 10–11 keeps `partiallyUpdateAppWidget()`.
         */
        fun progress(context: Context, important: Boolean) {
            val job = Downloads.jobs.lastOrNull { it.phase.active }
            val phase = job?.phase
            val pct = job?.percent?.let { if (it >= 0f) it.toInt() else -1 } ?: -2
            val phaseChanged = phase != lastPhase
            val key = "${Settings.edition}|${job?.id ?: 0}|$phase|$pct"
            val now = SystemClock.elapsedRealtime()
            val interval = if (Build.VERSION.SDK_INT >= 31) PROGRESS_INTERVAL_MS else LEGACY_PROGRESS_INTERVAL_MS
            if (!important && !phaseChanged) {
                if (key == lastProgressKey || now - last < interval) return
                if (!progressPending.compareAndSet(false, true)) return
            } else {
                progressPending.set(false)
            }
            last = now
            lastPhase = phase
            lastProgressKey = key
            val app = context.applicationContext
            later {
                progressPending.set(false)
                runCatching {
                    val ids = all(app)
                    if (ids.isEmpty()) {
                        clearActiveCache()
                        return@runCatching
                    }
                    val current = state()
                    val manager = AppWidgetManager.getInstance(app)
                    val edition = edition(Settings.edition)
                    Settings.widgetScene = ""
                    if (Build.VERSION.SDK_INT >= 31) {
                        val density = app.resources.displayMetrics.density
                        val file = History.present.firstOrNull()
                        val cache = obtainActiveCache(app, edition, density, file)
                        val tempStatuses = mutableListOf<Bitmap>()
                        val rv = if (!cache.mapRejected) {
                            buildFromCache(app, edition, cache, current, file, tempStatuses)
                        } else null
                        try {
                            for (id in ids) {
                                val ok = rv != null && runCatching {
                                    manager.updateAppWidget(id, rv)
                                }.onFailure {
                                    Journal.write(app, it)
                                }.isSuccess
                                if (!ok) {
                                    if (rv != null) cache.mapRejected = true
                                    runCatching {
                                        val p = plan(app, id)
                                        manager.updateAppWidget(id, views(app, p, currentState = current))
                                    }.onFailure { Journal.write(app, it) }
                                }
                            }
                        } finally {
                            tempStatuses.forEach { it.recycle() }
                            if (Downloads.active.isEmpty()) clearActiveCache()
                        }
                    } else {
                        val layoutId = widgetLayout(edition.key)
                        for (id in ids) {
                            val views = app.layout(layoutId).apply { status(app, plan(app, id), current) }
                            manager.partiallyUpdateAppWidget(id, views)
                        }
                    }
                }.onFailure { Journal.write(app, it) }
            }
        }

        private fun obtainActiveCache(context: Context, edition: Edition, density: Float, file: History.Entry?): ActiveCache {
            val key = CacheKey(edition.key, density, file?.uri)
            activeCache?.takeIf { it.key == key }?.let { return it }
            clearActiveCache()
            val frames = WidgetArt.frameSet(context, edition.key)
            val emblem = if (edition.console) null else WidgetArt.emblem(context, edition.key)
            val hasLast = file != null
            val slots = BREAKPOINTS.associate { bp ->
                val p = WidgetPlan(edition, bp.w, bp.h, density)
                val scene = WidgetArt.scene(context, p, bp.maxScale)
                val (main, second) = p.buttons(hasLast)
                val mainBmp = WidgetArt.buttonBitmap(context, p, main, "Pegar link", true, bp.maxScale)
                val secondBmp = if (second != null && hasLast) {
                    WidgetArt.buttonBitmap(context, p, second, "Ver", false, bp.maxScale)
                } else null
                bp.key to SlotCache(p, bp.maxScale, scene, main, mainBmp, second, secondBmp)
            }
            return ActiveCache(key, frames, emblem, slots).also { activeCache = it }
        }

        private fun buildFromCache(
            context: Context, edition: Edition, cache: ActiveCache, current: WidgetState,
            file: History.Entry?, tempStatuses: MutableList<Bitmap>,
        ): RemoteViews {
            val layoutId = widgetLayout(edition.key)
            val openRoot = open(context, null)
            val pasteAction = paste(context)
            val viewLastAction = file?.let {
                val intent = Gallery.showIntent(context, Uri.parse(it.uri), it.mime, it.title)
                PendingIntent.getActivity(context, 3, intent, FLAGS)
            }
            val map = cache.slots.mapValues { (_, slot) ->
                bindStatic(
                    context = context,
                    layoutId = layoutId,
                    plan = slot.plan,
                    sceneBitmap = slot.scene,
                    border = cache.frames,
                    deco = cache.emblem,
                    state = current,
                    maxScale = slot.maxScale,
                    mainRect = slot.mainRect,
                    mainBitmap = slot.mainBitmap,
                    secondRect = slot.secondRect,
                    secondBitmap = slot.secondBitmap,
                    openRoot = openRoot,
                    pasteAction = pasteAction,
                    viewLastAction = viewLastAction,
                    collectStatus = tempStatuses,
                )
            }
            return RemoteViews(map)
        }

        private fun drawAll(context: Context, ids: List<Int>, current: WidgetState = state()) {
            val manager = AppWidgetManager.getInstance(context)
            if (Build.VERSION.SDK_INT >= 31) {
                val edition = edition(Settings.edition)
                val density = context.resources.displayMetrics.density
                val file = History.present.firstOrNull()
                val rv = runCatching { responsiveViews(context, edition, density, currentState = current, file = file) }
                    .onFailure { Journal.write(context, it) }.getOrNull()
                var mapFailed = rv == null
                for (id in ids) {
                    val ok = !mapFailed && runCatching {
                        manager.updateAppWidget(id, rv!!)
                    }.onFailure {
                        Journal.write(context, it)
                        mapFailed = true
                    }.isSuccess
                    if (!ok) {
                        runCatching {
                            val p = plan(context, id)
                            manager.updateAppWidget(id, views(context, p, currentState = current))
                        }.onFailure { Journal.write(context, it) }
                    }
                }
                return
            }
            ids.forEach { draw(context, it) }
        }

        private fun draw(context: Context, id: Int, passedOptions: Bundle? = null) {
            val manager = AppWidgetManager.getInstance(context)
            if (Build.VERSION.SDK_INT >= 31) {
                val ok = runCatching {
                    val rv = responsiveViews(context, edition(Settings.edition), context.resources.displayMetrics.density)
                    manager.updateAppWidget(id, rv)
                }.onFailure {
                    Journal.write(context, it)
                }.isSuccess
                if (ok) return
            }
            runCatching {
                val p = plan(context, id, passedOptions)
                manager.updateAppWidget(id, views(context, p))
            }.onFailure { Journal.write(context, it) }
        }

        private fun responsiveViews(
            context: Context, edition: Edition, density: Float, sample: Boolean = false,
            currentState: WidgetState? = null, file: History.Entry? = if (sample) null else History.present.firstOrNull(),
        ): RemoteViews {
            val frames = WidgetArt.frameSet(context, edition.key)
            val emblem = if (edition.console) null else WidgetArt.emblem(context, edition.key)
            val resolvedState = currentState ?: if (sample) idle(null) else state()
            val map = BREAKPOINTS.associate { bp ->
                val p = WidgetPlan(edition, bp.w, bp.h, density)
                bp.key to views(context, p, sample, bp.maxScale, frames, emblem, resolvedState, file)
            }
            return RemoteViews(map)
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

        /** Size in dp; prefers OPTION_APPWIDGET_SIZES on Android 12+ when present. */
        private fun size(context: Context, options: Bundle): Pair<Int, Int> {
            val upright = context.resources.configuration.orientation != Configuration.ORIENTATION_LANDSCAPE
            if (Build.VERSION.SDK_INT >= 31) {
                @Suppress("DEPRECATION")
                val list = options.getParcelableArrayList<SizeF>(AppWidgetManager.OPTION_APPWIDGET_SIZES)
                    ?.filter { it.width > 0f && it.height > 0f }
                if (!list.isNullOrEmpty()) {
                    val picked = if (upright) {
                        list.minWithOrNull(compareBy<SizeF> { it.width }.thenByDescending { it.height })
                    } else {
                        list.maxWithOrNull(compareBy<SizeF> { it.width }.thenBy { -it.height })
                    }
                    if (picked != null) return picked.width.toInt() to picked.height.toInt()
                }
            }
            return options.getInt(if (upright) AppWidgetManager.OPTION_APPWIDGET_MIN_WIDTH else AppWidgetManager.OPTION_APPWIDGET_MAX_WIDTH) to
                options.getInt(if (upright) AppWidgetManager.OPTION_APPWIDGET_MAX_HEIGHT else AppWidgetManager.OPTION_APPWIDGET_MIN_HEIGHT)
        }

        private fun plan(context: Context, id: Int, passedOptions: Bundle? = null): WidgetPlan {
            val manager = AppWidgetManager.getInstance(context)
            val (width, height) = size(context, passedOptions ?: manager.getAppWidgetOptions(id))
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
        fun views(
            context: Context, plan: WidgetPlan, sample: Boolean = false, maxScale: Float = Scenery.ART,
            frames: WidgetArt.FrameSet? = null,
            emblem: Pair<Bitmap, Pair<Float, Float>>? = null,
            currentState: WidgetState? = null,
            lastFile: History.Entry? = if (sample) null else History.present.firstOrNull(),
        ): RemoteViews {
            val file = if (sample) null else lastFile
            val border = frames ?: WidgetArt.frameSet(context, plan.edition.key)
            val deco = if (plan.edition.console) null else (emblem ?: WidgetArt.emblem(context, plan.edition.key))
            val sceneBitmap = WidgetArt.scene(context, plan, maxScale)
            val (main, second) = plan.buttons(file != null)
            val mainBitmap = WidgetArt.buttonBitmap(context, plan, main, "Pegar link", true, maxScale)
            val secondBitmap = if (second != null && file != null) {
                WidgetArt.buttonBitmap(context, plan, second, "Ver", false, maxScale)
            } else null
            val viewLastAction = if (second != null && file != null) {
                val intent = Gallery.showIntent(context, Uri.parse(file.uri), file.mime, file.title)
                PendingIntent.getActivity(context, 3, intent, FLAGS)
            } else null
            return bindStatic(
                context = context,
                layoutId = widgetLayout(plan.edition.key),
                plan = plan,
                sceneBitmap = sceneBitmap,
                border = border,
                deco = deco,
                state = currentState ?: if (sample) idle(null) else state(),
                maxScale = maxScale,
                mainRect = main,
                mainBitmap = mainBitmap,
                secondRect = second,
                secondBitmap = secondBitmap,
                openRoot = open(context, null),
                pasteAction = paste(context),
                viewLastAction = viewLastAction,
                collectStatus = null,
            )
        }

        private fun bindStatic(
            context: Context,
            layoutId: Int,
            plan: WidgetPlan,
            sceneBitmap: Bitmap,
            border: WidgetArt.FrameSet,
            deco: Pair<Bitmap, Pair<Float, Float>>?,
            state: WidgetState,
            maxScale: Float,
            mainRect: RectF,
            mainBitmap: Bitmap,
            secondRect: RectF?,
            secondBitmap: Bitmap?,
            openRoot: PendingIntent,
            pasteAction: PendingIntent,
            viewLastAction: PendingIntent?,
            collectStatus: MutableList<Bitmap>?,
        ): RemoteViews {
            val views = context.layout(layoutId)
            views.setImageViewBitmap(R.id.scene, sceneBitmap)
            val hTiles = max(1, ((plan.w - 120) / 120).roundToInt()).coerceAtMost(3)
            val vTiles = max(1, ((plan.h - 120) / 120).roundToInt()).coerceAtMost(2)
            views.setImageViewBitmap(R.id.f_tl, border.tl)
            views.setImageViewBitmap(R.id.f_tr, border.tr)
            views.setImageViewBitmap(R.id.f_bl, border.bl)
            views.setImageViewBitmap(R.id.f_br, border.br)
            views.setImageViewBitmap(R.id.f_t, border.top(hTiles))
            views.setImageViewBitmap(R.id.f_b, border.bottom(hTiles))
            views.setImageViewBitmap(R.id.f_l, border.left(vTiles))
            views.setImageViewBitmap(R.id.f_r, border.right(vTiles))
            views.setOnClickPendingIntent(android.R.id.background, openRoot)

            if (deco != null) {
                views.setViewVisibility(R.id.emblem_r, View.VISIBLE)
                views.placeSlot(
                    plan, WidgetArt.emblemArea(plan, deco.second.first, deco.second.second),
                    R.id.emblem_r, R.id.emblem_l, R.id.emblem_b, R.id.emblem_t,
                )
                views.setImageViewBitmap(R.id.emblem, deco.first)
            } else {
                views.setViewVisibility(R.id.emblem_r, View.GONE)
            }

            views.placeSlot(plan, plan.figure, R.id.fig_r, R.id.fig_l, R.id.fig_b, R.id.fig_t)

            val statusRect = plan.status
            if (statusRect != null) {
                views.setViewVisibility(R.id.status_r, View.VISIBLE)
                views.placeSlot(plan, statusRect, R.id.status_r, R.id.status_l, R.id.status_b, R.id.status_t)
                views.status(context, plan, state, maxScale, collectStatus)
            } else {
                views.setViewVisibility(R.id.status_r, View.GONE)
            }

            views.placeSlot(plan, mainRect, R.id.main_r, R.id.main_l, R.id.main_b, R.id.main_t)
            views.setImageViewBitmap(R.id.touch_main, mainBitmap)
            views.setContentDescription(R.id.touch_main, "Pegar link")
            views.setOnClickPendingIntent(R.id.touch_main, pasteAction)

            if (secondRect != null && secondBitmap != null && viewLastAction != null) {
                views.setViewVisibility(R.id.second_r, View.VISIBLE)
                views.placeSlot(plan, secondRect, R.id.second_r, R.id.second_l, R.id.second_b, R.id.second_t)
                views.setImageViewBitmap(R.id.touch_second, secondBitmap)
                views.setContentDescription(R.id.touch_second, "Ver la última descarga")
                views.setOnClickPendingIntent(R.id.touch_second, viewLastAction)
            } else {
                views.setViewVisibility(R.id.second_r, View.GONE)
            }
            return views
        }

        private fun Context.layout(id: Int) = RemoteViews(packageName, id)

        /** Text and progress; it changes alone during a download. */
        private fun RemoteViews.status(
            context: Context, plan: WidgetPlan, state: WidgetState,
            maxScale: Float = Scenery.ART, collect: MutableList<Bitmap>? = null,
        ) {
            val picture = WidgetArt.status(context, plan, state, maxScale) ?: return
            collect?.add(picture)
            setImageViewBitmap(R.id.status, picture)
            setContentDescription(R.id.status, "${state.title}. ${state.line}")
            val listed = state.percent != null || state.tone != WidgetState.Tone.QUIET
            setOnClickPendingIntent(R.id.status, open(context, if (listed) MainActivity.ACTION_DOWNLOADS else null))
        }

        /**
         * Positions a static slot using fractional LinearLayout weight sums, matching the widget's relative coordinates
         * without calling removeAllViews/addView so AppWidgetHostView recycles the layout and ViewFlipper in place.
         */
        private fun RemoteViews.placeSlot(
            plan: WidgetPlan, area: RectF,
            rightId: Int, leftId: Int, bottomId: Int, topId: Int,
        ) {
            val right = min(area.right, plan.w)
            val bottom = min(area.bottom, plan.h)
            setFloat(rightId, "setWeightSum", plan.w / right)
            setFloat(leftId, "setWeightSum", right / (right - area.left))
            setFloat(bottomId, "setWeightSum", plan.h / bottom)
            setFloat(topId, "setWeightSum", bottom / (bottom - area.top))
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
