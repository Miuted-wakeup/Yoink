package com.descargador

import android.animation.ValueAnimator
import android.content.Context
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.os.Handler
import android.os.Looper
import android.os.SystemClock
import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.CubicBezierEasing
import androidx.compose.animation.core.tween
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.Image
import androidx.compose.foundation.clickable
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.size
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.drawWithContent
import androidx.compose.ui.graphics.FilterQuality
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.graphics.drawscope.drawIntoCanvas
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.graphics.nativeCanvas
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.LocalLifecycleOwner
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.IntOffset
import androidx.compose.ui.unit.IntSize
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleEventObserver
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import kotlin.math.exp
import kotlin.math.max
import kotlin.math.min
import kotlin.math.pow
import kotlin.math.roundToInt
import kotlin.math.tan
import kotlin.random.Random

/**
 * Self-contained pop-up windows for a newer version ("Novedades") and right after updating ("Versión X").
 *
 * Only the single card shell, typography layer, and face currently shown are decoded, and they are freed when
 * the notice leaves the screen. Nothing wakes [Clock], so a settled notice uses zero processor time.
 */
object Notice {
    private const val AUTO_HIDE_MS = 25_000L
    private const val RECYCLE_DELAY_MS = 500L
    private const val ENTRANCE_DELAY_MS = 300L
    private val main = Handler(Looper.getMainLooper())
    private const val SLIDE_IN_MS = 550
    private const val GLITCH_IN_MS = 600
    private const val SLIDE_OUT_MS = 220
    private const val SLIDE_DISTANCE_U = 330f

    // Tight cropped card geometry in 480-wide units.
    private const val BODY_W = 288f
    private const val BODY_H = 130f
    private const val ML = 22f
    private const val MT = 18f
    private const val CARD_W = 332f
    private const val CARD_H = 174f
    private const val PORTRAIT_X = 31f
    private const val PORTRAIT_Y = 50f
    private const val PORTRAIT_W = 106f
    private const val PORTRAIT_H = 89f
    private const val TEXT_X = 136f // ML + 114
    private const val TEXT_Y = 50f  // MT + 32
    private const val TEXT_W = 168f
    private const val TEXT_H = 92f

    private const val DIGITS = "0123456789."
    private val SLIDE_EASE = CubicBezierEasing(0.2f, 1.35f, 0.45f, 1f)
    private val EXIT_EASE = CubicBezierEasing(0.42f, 0f, 1f, 1f)

    // Body top-left placement on a 480 x 1067 canvas from the approved design.
    private val PLACE = mapOf(
        "rias" to (182f to 286f),
        "riyo" to (182f to 286f),
        "rebecca" to (182f to 286f),
        "maka" to (182f to 286f),
        "schooldays" to (8f to 42f),
        "lain" to (182f to 392f),
    )

    private val BEFORE_FACE = mapOf(
        "rias" to "3",
        "riyo" to "1",
        "rebecca" to "1",
        "maka" to "3",
        "schooldays" to "3",
        "lain" to "7",
    )

    private val AFTER_FACES = mapOf(
        "rias" to listOf("5", "1"),
        "riyo" to listOf("2"),
        "rebecca" to listOf("3"),
        "maka" to listOf("4", "5", "6"),
        "schooldays" to listOf("4", "5", "6"),
        "lain" to listOf("6", "8", "9"),
    )

    private class FaceSpec(
        val unique: Int,
        val cols: Int,
        val order: IntArray,
        val ms: Long,
        val rounds: Int,
        val signal: Boolean = false,
    )

    private fun seq(n: Int) = IntArray(n) { it }

    private val FACE_SPECS = mapOf(
        "rias_3" to FaceSpec(33, 6, seq(33), 80, 1),
        "rias_5" to FaceSpec(18, 6, seq(18), 70, 1),
        "rias_1" to FaceSpec(1, 1, intArrayOf(0), 0, 1),
        "riyo_1" to FaceSpec(
            25, 6,
            intArrayOf(
                0, 1, 1, 2, 2, 3, 4, 5, 6, 7, 8, 9, 10, 10, 11, 11, 12, 12, 13, 13,
                14, 15, 15, 16, 16, 17, 17, 18, 18, 19, 19, 20, 20, 21, 21, 22, 23, 23, 24,
            ),
            67, 1,
        ),
        "riyo_2" to FaceSpec(
            9, 6,
            intArrayOf(0, 1, 2, 3, 4, 5, 6, 7, 8, 8, 8, 8, 8, 8, 8, 8, 8, 8, 8, 8, 8),
            83, 1,
        ),
        "rebecca_1" to FaceSpec(1, 1, intArrayOf(0), 0, 1),
        "rebecca_3" to FaceSpec(17, 6, seq(17), 100, 1),
        "maka_3" to FaceSpec(12, 6, seq(12), 50, 4),
        "maka_4" to FaceSpec(26, 6, seq(26), 100, 1),
        "maka_5" to FaceSpec(19, 6, seq(19), 100, 1),
        "maka_6" to FaceSpec(30, 6, seq(30), 100, 1),
        "schooldays_3" to FaceSpec(20, 6, seq(20), 100, 1),
        "schooldays_4" to FaceSpec(40, 6, seq(40), 66, 1),
        "schooldays_5" to FaceSpec(
            9, 6,
            intArrayOf(
                0, 0, 1, 2, 3, 3, 3, 3, 3, 3, 3, 3, 3, 3, 3, 3, 3, 3, 3, 3, 3, 3,
                4, 5, 5, 6, 6, 6, 6, 6, 7, 7, 8,
            ),
            100, 1,
        ),
        "schooldays_6" to FaceSpec(3, 3, seq(3), 300, 1),
        "lain_7" to FaceSpec(1, 1, intArrayOf(0), 70, 1, signal = true),
        "lain_6" to FaceSpec(1, 1, intArrayOf(0), 70, 1, signal = true),
        "lain_8" to FaceSpec(1, 1, intArrayOf(0), 70, 1, signal = true),
        "lain_9" to FaceSpec(1, 1, intArrayOf(0), 70, 1, signal = true),
    )

    private class DigitSpec(
        val cellU: Int,
        val heightU: Int,
        val padU: Int,
        val startXU: Float,
        val topYU: Float,
        val advsU: FloatArray,
    )

    private val DIGIT_SPECS = mapOf(
        "rias" to DigitSpec(24, 36, 6, 211.21f, 33f, floatArrayOf(11.25f, 11.25f, 11.25f, 11.25f, 11.25f, 11.25f, 11.25f, 11.25f, 11.25f, 11.25f, 5.5f)),
        "riyo" to DigitSpec(17, 36, 2, 203.0f, 33f, floatArrayOf(12.5f, 8.75f, 11.75f, 12.25f, 11.5f, 12.5f, 12.5f, 9.0f, 12.5f, 12.5f, 4.25f)),
        "rebecca" to DigitSpec(17, 36, 2, 211.5f, 33f, floatArrayOf(12.5f, 8.75f, 11.75f, 12.25f, 11.5f, 12.5f, 12.5f, 9.0f, 12.5f, 12.5f, 4.25f)),
        "maka" to DigitSpec(17, 36, 2, 204.5f, 33f, floatArrayOf(11.75f, 7.25f, 11.0f, 11.25f, 12.25f, 11.75f, 11.0f, 10.75f, 12.0f, 11.0f, 4.75f)),
        "schooldays" to DigitSpec(17, 36, 2, 204.5f, 33f, floatArrayOf(11.75f, 7.25f, 11.0f, 11.25f, 12.25f, 11.75f, 11.0f, 10.75f, 12.0f, 11.0f, 4.75f)),
        "lain" to DigitSpec(16, 36, 2, 217.0f, 33f, floatArrayOf(11.5f, 11.5f, 11.5f, 11.5f, 11.5f, 11.5f, 11.5f, 11.5f, 11.5f, 11.5f, 11.5f)),
    )

    // Glitch entrance keyframes matching the approved preview: (t, alpha, dxU, skewDeg).
    private data class GlitchKey(val t: Float, val alpha: Float, val dx: Float, val skewDeg: Float)

    private val GLITCH_KEYS = listOf(
        GlitchKey(0.00f, 0.00f, 0f, 0f),
        GlitchKey(0.12f, 1.00f, -20f, 14f),
        GlitchKey(0.26f, 0.15f, 0f, 0f),
        GlitchKey(0.38f, 1.00f, 12f, -9f),
        GlitchKey(0.54f, 0.50f, 0f, 0f),
        GlitchKey(0.68f, 1.00f, -6f, 0f),
        GlitchKey(0.82f, 1.00f, 0f, 0f),
    )

    private enum class Mode { NONE, BEFORE, AFTER }

    private var pendingMode by mutableStateOf(Mode.NONE)
    private var pendingVersion by mutableStateOf("")
    private var suppressedBeforeThisRun = false
    private var activeAfterFace = ""
    private var activeAfterEdition = ""
    private var remainingMs = AUTO_HIDE_MS
    private var hasEntered = false

    fun onLaunch(context: Context) {
        val current = BuildConfig.VERSION_NAME
        val seen = Settings.seenVersion
        if (seen.isEmpty()) {
            val info = runCatching {
                @Suppress("DEPRECATION")
                context.packageManager.getPackageInfo(context.packageName, 0)
            }.getOrNull()
            val updatedFromOlder = info != null && info.firstInstallTime != info.lastUpdateTime
            if (updatedFromOlder) {
                queueAfter(current)
            } else {
                Settings.seenVersion = current
            }
        } else if (Updates.newer(current, seen)) {
            queueAfter(current)
        } else if (seen != current) {
            Settings.seenVersion = current
        }
    }

    private fun queueAfter(version: String) {
        pendingMode = Mode.AFTER
        pendingVersion = version
        suppressedBeforeThisRun = true
        remainingMs = AUTO_HIDE_MS
        hasEntered = false
        activeAfterFace = ""
        activeAfterEdition = ""
    }

    fun onBackground() {
        if (pendingMode == Mode.NONE) {
            suppressedBeforeThisRun = false
        }
    }

    fun markNotified(version: String) {
        if (version.isEmpty()) return
        if (Settings.noticedVersion.isEmpty() || Updates.newer(version, Settings.noticedVersion)) {
            Settings.noticedVersion = version
        }
        if (pendingMode == Mode.BEFORE && pendingVersion == version) {
            clearActive()
        }
    }

    private fun clearActive() {
        pendingMode = Mode.NONE
        pendingVersion = ""
        remainingMs = AUTO_HIDE_MS
        hasEntered = false
        activeAfterFace = ""
        activeAfterEdition = ""
    }

    private fun pickAfterFace(key: String): String {
        if (activeAfterEdition == key && activeAfterFace.isNotEmpty()) return activeAfterFace
        val pool = AFTER_FACES[key].orEmpty()
        if (pool.isEmpty()) return ""
        val picked = if (pool.size == 1) {
            pool.first()
        } else {
            val map = parseFaceMap(Settings.afterFaces)
            val prev = map[key]
            val candidates = pool.filter { it != prev }.ifEmpty { pool }
            val chosen = candidates[Random.nextInt(candidates.size)]
            map[key] = chosen
            Settings.afterFaces = map.entries.joinToString(",") { "${it.key}:${it.value}" }
            chosen
        }
        activeAfterEdition = key
        activeAfterFace = picked
        return picked
    }

    private fun parseFaceMap(raw: String): MutableMap<String, String> {
        val out = LinkedHashMap<String, String>()
        if (raw.isBlank()) return out
        raw.split(',').forEach { entry ->
            val key = entry.substringBefore(':', "")
            val value = entry.substringAfter(':', "")
            if (key.isNotEmpty() && value.isNotEmpty()) out[key] = value
        }
        return out
    }

    private fun decodeAsset(context: Context, name: String): Bitmap? = runCatching {
        context.assets.open("notice/$name").use { BitmapFactory.decodeStream(it) }
    }.getOrNull()

    /** Pure Kotlin port of Lain's bad-signal tune-in animation (26 frames). */
    private class SignalPlayer(clean: Bitmap) {
        private val w = clean.width
        private val h = clean.height
        private val src = IntArray(w * h)
        private val sea = IntArray(w * h)
        private val out = IntArray(w * h)
        private val rng = Random(11)
        val bitmap: Bitmap = Bitmap.createBitmap(w, h, Bitmap.Config.ARGB_8888)
        private val lut = IntArray(256) { v ->
            val s = (v / 255.0).pow(0.9)
            val r = (2 + 62 * s).roundToInt().coerceIn(0, 255)
            val g = (22 + 218 * s).roundToInt().coerceIn(0, 255)
            val b = (32 + 196 * s).roundToInt().coerceIn(0, 255)
            (0xFF shl 24) or (r shl 16) or (g shl 8) or b
        }

        init {
            clean.getPixels(src, 0, w, 0, 0, w, h)
            for (i in src.indices) {
                val c = src[i]
                val lum = (0.30 * ((c shr 16) and 0xFF) + 0.59 * ((c shr 8) and 0xFF) + 0.11 * (c and 0xFF))
                    .toInt().coerceIn(0, 255)
                sea[i] = lut[lum]
            }
        }

        fun render(index: Int): Boolean {
            if (index >= COUNT - 1) return true
            val sx = w / 284f
            val sy = h / 230f
            val k = index.toFloat() / (COUNT - 1)
            val bad = max(0f, 1f - k / 0.72f).pow(1.3f) + if (index == COUNT - 7 || index == COUNT - 6) 0.34f else 0f
            val line = (k - 0.16f) / 0.42f * h
            val shifts = IntArray(h)
            val rhMin = max(1, (4f * sy).roundToInt())
            val rhSpan = max(1, (26f * sy).roundToInt())
            val maxShift = max(1, (46f * sx).roundToInt())
            repeat((9f * bad).roundToInt()) {
                val ry = rng.nextInt(h)
                val rh = rhMin + rng.nextInt(rhSpan)
                val shift = ((rng.nextInt(2 * maxShift + 1) - maxShift) * bad).roundToInt()
                for (yy in ry until min(h, ry + rh)) shifts[yy] = shift
            }
            val roll = (70f * sy * max(0f, 0.30f - k) * if (index % 2 == 1) 1f else -0.6f).roundToInt()
            val meltY = if (index < 7) (h * (0.42f + 0.07f * index)).roundToInt() else h
            val meltDiv = if (index < 7) 9 - index else 1
            val sR = (-9f * sx * bad).roundToInt()
            val sB = (9f * sx * bad).roundToInt()
            val noiseW = min(1f, 0.30f * bad)
            val invNoise = 1f - noiseW
            val hw = w / 2
            val noiseRow = FloatArray(hw)
            val glowActive = line > 0f && line < h
            val sigma = max(1f, 5f * sy)

            for (r in 0 until h) {
                val baseY = (r + roll).mod(h)
                val srcY = if (r > meltY) (meltY + (r - meltY) / meltDiv + roll).mod(h) else baseY
                val rowArr = if (srcY < line) src else sea
                val rowOff = srcY * w
                val dxBase = shifts[r]
                val offR = (dxBase + sR).mod(w)
                val offG = dxBase.mod(w)
                val offB = (dxBase + sB).mod(w)
                val q = if (glowActive) exp(-((r - line) / sigma).let { it * it }) * 0.6f else 0f
                val invQ = 1f - q
                if (noiseW > 0.01f) {
                    for (nx in 0 until hw) noiseRow[nx] = rng.nextInt(256) * noiseW
                }
                val dstOff = r * w
                for (x in 0 until w) {
                    val pR = rowArr[rowOff + (x + offR).mod(w)]
                    val pG = rowArr[rowOff + (x + offG).mod(w)]
                    val pB = rowArr[rowOff + (x + offB).mod(w)]
                    var cr = ((pR shr 16) and 0xFF).toFloat()
                    var cg = ((pG shr 8) and 0xFF).toFloat()
                    var cb = (pB and 0xFF).toFloat()
                    if (noiseW > 0.01f) {
                        val nv = noiseRow[(x / 2).coerceAtMost(hw - 1)]
                        cr = cr * invNoise + nv
                        cg = cg * invNoise + nv
                        cb = cb * invNoise + nv
                    }
                    if (q > 0f) {
                        cr = cr * invQ + 143f * q
                        cg = cg * invQ + 246f * q
                        cb = cb * invQ + 255f * q
                    }
                    val ri = cr.toInt().coerceIn(0, 255)
                    val gi = cg.toInt().coerceIn(0, 255)
                    val bi = cb.toInt().coerceIn(0, 255)
                    out[dstOff + x] = (0xFF shl 24) or (ri shl 16) or (gi shl 8) or bi
                }
            }
            bitmap.setPixels(out, 0, w, 0, 0, w, h)
            return false
        }

        fun release() {
            if (!bitmap.isRecycled) bitmap.recycle()
        }

        companion object {
            const val COUNT = 26
        }
    }

    private class LoadedAssets(
        val cardRaw: Bitmap,
        val textRaw: Bitmap,
        val digitsRaw: Bitmap?,
        val faceRaw: Bitmap,
        val card: ImageBitmap,
        val text: ImageBitmap,
        val digits: ImageBitmap?,
        val face: ImageBitmap,
        val spec: FaceSpec,
    ) {
        fun recycle() {
            if (!cardRaw.isRecycled) cardRaw.recycle()
            if (!textRaw.isRecycled) textRaw.recycle()
            if (digitsRaw != null && !digitsRaw.isRecycled) digitsRaw.recycle()
            if (!faceRaw.isRecycled) faceRaw.recycle()
        }
    }

    @Composable
    fun Overlay() {
        val edition = LocalEdition.current
        val context = LocalContext.current
        val latest = Updates.news
        // Check if a "before" notice became eligible after a daily/manual check.
        if (pendingMode == Mode.NONE && !suppressedBeforeThisRun && latest.isNotEmpty() &&
            Updates.newer(latest, Settings.noticedVersion)
        ) {
            pendingMode = Mode.BEFORE
            pendingVersion = latest
            remainingMs = AUTO_HIDE_MS
            hasEntered = false
        }

        val mode = pendingMode
        if (mode == Mode.NONE) return
        val hidden = Overlays.current != Overlay.NONE || Finder.analysis != null || Finder.busy
        if (hidden) return

        val key = edition.key
        val version = pendingVersion
        val faceId = remember(mode, key, version) {
            if (mode == Mode.BEFORE) BEFORE_FACE[key].orEmpty() else pickAfterFace(key)
        }
        val spec = FACE_SPECS["${key}_$faceId"] ?: return
        val whenName = if (mode == Mode.BEFORE) "before" else "after"

        var assets by remember(mode, key, faceId) { mutableStateOf<LoadedAssets?>(null) }
        var disposed by remember(mode, key, faceId) { mutableStateOf(false) }

        DisposableEffect(mode, key, faceId) {
            onDispose {
                disposed = true
                val stale = assets
                assets = null
                if (stale != null) main.postDelayed({ stale.recycle() }, RECYCLE_DELAY_MS)
            }
        }

        LaunchedEffect(mode, key, faceId) {
            val loaded = withContext(Dispatchers.IO) {
                val card = decodeAsset(context, "card_$key.webp") ?: return@withContext null
                val text = decodeAsset(context, "text_${key}_$whenName.webp") ?: run {
                    card.recycle(); return@withContext null
                }
                val digits = if (mode == Mode.AFTER) decodeAsset(context, "digits_$key.webp") else null
                val face = decodeAsset(context, "face_${key}_$faceId.webp") ?: run {
                    card.recycle(); text.recycle(); digits?.recycle(); return@withContext null
                }
                LoadedAssets(
                    card, text, digits, face,
                    card.asImageBitmap(), text.asImageBitmap(), digits?.asImageBitmap(), face.asImageBitmap(),
                    spec,
                )
            }
            if (disposed) {
                loaded?.recycle()
                return@LaunchedEffect
            }
            if (loaded != null) {
                assets = loaded
                if (mode == Mode.AFTER) {
                    Settings.seenVersion = BuildConfig.VERSION_NAME
                }
            }
        }

        val ready = assets ?: return
        NoticeCard(
            edition = edition,
            mode = mode,
            version = version,
            assets = ready,
            onDismiss = { openPage ->
                if (mode == Mode.BEFORE) markNotified(version) else clearActive()
                if (openPage) {
                    if (mode == Mode.BEFORE) Updates.open(context) else Updates.openChanges(context)
                }
            },
        )
    }

    @Composable
    private fun NoticeCard(
        edition: Edition,
        mode: Mode,
        version: String,
        assets: LoadedAssets,
        onDismiss: (Boolean) -> Unit,
    ) {
        val unit = LocalUnit.current
        val density = LocalDensity.current
        val scope = rememberCoroutineScope()
        val lifecycleOwner = LocalLifecycleOwner.current
        val animated = remember { ValueAnimator.areAnimatorsEnabled() }
        val isLeft = edition.key == "schooldays"
        val isLain = edition.key == "lain"
        val offscreenX = if (isLeft) -SLIDE_DISTANCE_U else SLIDE_DISTANCE_U

        var lifecycleStarted by remember {
            mutableStateOf(lifecycleOwner.lifecycle.currentState.isAtLeast(Lifecycle.State.STARTED))
        }
        DisposableEffect(lifecycleOwner) {
            val observer = LifecycleEventObserver { _, event ->
                when (event) {
                    Lifecycle.Event.ON_START -> lifecycleStarted = true
                    Lifecycle.Event.ON_STOP -> lifecycleStarted = false
                    else -> Unit
                }
            }
            lifecycleOwner.lifecycle.addObserver(observer)
            onDispose { lifecycleOwner.lifecycle.removeObserver(observer) }
        }

        var exiting by remember { mutableStateOf(false) }
        var entranceDone by remember { mutableStateOf(hasEntered || !animated) }
        val slideX = remember { Animatable(if (hasEntered || !animated || isLain) 0f else offscreenX) }
        var glitchAlpha by remember { mutableFloatStateOf(if (isLain && !hasEntered && animated) 0f else 1f) }
        var glitchDx by remember { mutableFloatStateOf(0f) }
        var glitchSkew by remember { mutableFloatStateOf(0f) }

        val spec = assets.spec
        val isMoving = animated && (spec.signal || spec.order.size > 1) && spec.ms > 0
        var playStep by remember(assets) { mutableIntStateOf(if (isMoving && !hasEntered) 0 else -1) }
        var signalTick by remember(assets) { mutableIntStateOf(0) }
        var signalPlayer by remember(assets) { mutableStateOf<SignalPlayer?>(null) }
        var cardDisposed by remember(assets) { mutableStateOf(false) }

        fun releaseSignalLater() {
            val stale = signalPlayer ?: return
            signalPlayer = null
            main.postDelayed({ stale.release() }, RECYCLE_DELAY_MS)
        }

        DisposableEffect(assets) {
            onDispose {
                cardDisposed = true
                releaseSignalLater()
            }
        }

        // Pre-render signal frame 0 before Lain's glitch-in starts so there is no full-color flash.
        LaunchedEffect(assets) {
            if (spec.signal && isMoving && !hasEntered && signalPlayer == null) {
                val player = withContext(Dispatchers.IO) {
                    SignalPlayer(assets.faceRaw).also { it.render(0) }
                }
                if (cardDisposed) {
                    player.release()
                } else {
                    signalPlayer = player
                    signalTick++
                }
            }
        }

        val exit: (Boolean) -> Unit = remember(edition.key, mode, version) {
            { openPage ->
                if (!exiting) {
                    exiting = true
                    scope.launch {
                        if (animated) {
                            slideX.animateTo(offscreenX, tween(SLIDE_OUT_MS, easing = EXIT_EASE))
                        }
                        onDismiss(openPage)
                    }
                }
            }
        }

        // Entrance animation (runs once per notice).
        LaunchedEffect(assets) {
            if (!entranceDone) {
                delay(ENTRANCE_DELAY_MS)
                if (isLain) {
                    val start = SystemClock.uptimeMillis()
                    while (true) {
                        val t = ((SystemClock.uptimeMillis() - start).toFloat() / GLITCH_IN_MS).coerceIn(0f, 1f)
                        var kf = GLITCH_KEYS.first()
                        for (candidate in GLITCH_KEYS) if (t >= candidate.t) kf = candidate
                        glitchAlpha = kf.alpha
                        glitchDx = kf.dx
                        glitchSkew = kf.skewDeg
                        if (t >= 1f) break
                        delay(16)
                    }
                    glitchAlpha = 1f
                    glitchDx = 0f
                    glitchSkew = 0f
                } else {
                    slideX.animateTo(0f, tween(SLIDE_IN_MS, easing = SLIDE_EASE))
                }
                entranceDone = true
                hasEntered = true
            }
        }

        // One-shot face playback after entrance; stops cleanly on last frame.
        LaunchedEffect(entranceDone, assets) {
            if (!entranceDone || exiting || !isMoving) return@LaunchedEffect
            if (playStep < 0) return@LaunchedEffect
            val total = if (spec.signal) SignalPlayer.COUNT else spec.order.size * spec.rounds
            val player = if (spec.signal) {
                signalPlayer ?: withContext(Dispatchers.IO) { SignalPlayer(assets.faceRaw) }.also { signalPlayer = it }
            } else null
            for (step in 0 until total) {
                if (exiting) break
                if (player != null) {
                    val done = withContext(Dispatchers.IO) { player.render(step) }
                    if (done) {
                        playStep = -1
                        releaseSignalLater()
                    } else {
                        playStep = step
                        signalTick++
                    }
                } else {
                    playStep = step
                }
                if (step < total - 1) delay(spec.ms)
            }
            if (player != null) {
                playStep = -1
                releaseSignalLater()
            } else {
                playStep = spec.order.size * spec.rounds - 1
            }
        }

        // 25-second auto-dismiss timer, single delay paused/saved when hidden or stopped.
        LaunchedEffect(lifecycleStarted, exiting, assets) {
            if (!lifecycleStarted || exiting) return@LaunchedEffect
            val wait = remainingMs.coerceAtLeast(0L)
            if (wait == 0L) {
                exit(false)
                return@LaunchedEffect
            }
            val startedAt = SystemClock.uptimeMillis()
            try {
                delay(wait)
                remainingMs = 0L
                exit(false)
            } finally {
                val elapsed = (SystemClock.uptimeMillis() - startedAt).coerceAtLeast(0L)
                remainingMs = (wait - elapsed).coerceAtLeast(0L)
            }
        }

        BoxWithConstraints(Modifier.fillMaxSize()) {
            val unitPx = with(density) { unit.toPx() }
            val maxHeightU = maxHeight / unit
            val topUnits = (maxHeightU - 675f).coerceIn(210f, 392f)
            val (baseX, baseY) = PLACE[edition.key] ?: (182f to 286f)
            val bodyY = when (edition.key) {
                "rias", "riyo", "rebecca", "maka" -> (baseY - (392f - topUnits)).coerceAtLeast(42f)
                else -> baseY
            }
            val cardX = (baseX - ML).u
            val cardY = (bodyY - MT).u
            val actionLabel = if (mode == Mode.BEFORE) "Actualizar" else "Ver cambios"

            Box(
                Modifier
                    .offset(cardX, cardY)
                    .size(CARD_W.u, CARD_H.u)
                    .graphicsLayer {
                        translationX = (slideX.value + glitchDx) * unitPx
                        alpha = glitchAlpha
                    }
                    .drawWithContent {
                        if (kotlin.math.abs(glitchSkew) > 0.01f) {
                            drawIntoCanvas { canvas ->
                                val nc = canvas.nativeCanvas
                                nc.save()
                                nc.translate(size.width / 2f, size.height / 2f)
                                nc.skew(tan(Math.toRadians(glitchSkew.toDouble())).toFloat(), 0f)
                                nc.translate(-size.width / 2f, -size.height / 2f)
                                drawContent()
                                nc.restore()
                            }
                        } else {
                            drawContent()
                        }
                    },
            ) {
                // 1. Portrait slot underneath the card shell.
                val sp = signalPlayer
                val tick = signalTick
                if (spec.signal && sp != null && playStep >= 0 && !sp.bitmap.isRecycled) {
                    val bmp = sp.bitmap
                    Canvas(Modifier.offset(PORTRAIT_X.u, PORTRAIT_Y.u).size(PORTRAIT_W.u, PORTRAIT_H.u)) {
                        @Suppress("UNUSED_EXPRESSION") tick
                        if (!bmp.isRecycled) {
                            drawImage(
                                bmp.asImageBitmap(),
                                dstSize = IntSize(size.width.roundToInt(), size.height.roundToInt()),
                                filterQuality = FilterQuality.Medium,
                            )
                        }
                    }
                } else {
                    Canvas(Modifier.offset(PORTRAIT_X.u, PORTRAIT_Y.u).size(PORTRAIT_W.u, PORTRAIT_H.u)) {
                        val rows = (spec.unique + spec.cols - 1) / spec.cols
                        val fw = assets.face.width / spec.cols
                        val fh = assets.face.height / rows
                        val idx = if (spec.signal) 0 else if (playStep < 0) spec.order.last() else spec.order[playStep % spec.order.size]
                        val col = idx % spec.cols
                        val row = idx / spec.cols
                        drawImage(
                            assets.face,
                            srcOffset = IntOffset(col * fw, row * fh),
                            srcSize = IntSize(fw, fh),
                            dstSize = IntSize(size.width.roundToInt(), size.height.roundToInt()),
                            filterQuality = FilterQuality.Medium,
                        )
                    }
                }

                // 2. Card shell with transparent portrait cutout and frame/props.
                Image(
                    assets.card,
                    contentDescription = null,
                    modifier = Modifier.fillMaxSize(),
                    contentScale = ContentScale.FillBounds,
                    filterQuality = FilterQuality.Medium,
                )

                // 3. Pre-rendered typography layer.
                Image(
                    assets.text,
                    contentDescription = null,
                    modifier = Modifier.offset(TEXT_X.u, TEXT_Y.u).size(TEXT_W.u, TEXT_H.u),
                    contentScale = ContentScale.FillBounds,
                    filterQuality = FilterQuality.Medium,
                )

                // 4. Dynamic version digits for "Versión X".
                if (mode == Mode.AFTER && assets.digits != null) {
                    val dm = DIGIT_SPECS[edition.key]
                    if (dm != null) {
                        val digitsImg = assets.digits
                        Canvas(Modifier.fillMaxSize()) {
                            val cellPx = dm.cellU * 2
                            val cellHPx = dm.heightU * 2
                            var cx = dm.startXU
                            for (ch in version) {
                                val idx = DIGITS.indexOf(ch)
                                if (idx < 0) continue
                                drawImage(
                                    digitsImg,
                                    srcOffset = IntOffset(idx * cellPx, 0),
                                    srcSize = IntSize(cellPx, cellHPx),
                                    dstOffset = IntOffset(
                                        ((ML + cx - dm.padU) * unitPx).roundToInt(),
                                        ((MT + dm.topYU) * unitPx).roundToInt(),
                                    ),
                                    dstSize = IntSize(
                                        (dm.cellU * unitPx).roundToInt(),
                                        (dm.heightU * unitPx).roundToInt(),
                                    ),
                                    filterQuality = FilterQuality.Medium,
                                )
                                cx += dm.advsU[idx]
                            }
                        }
                    }
                }

                // 5. Full-body tap target (opens release/changes).
                Box(
                    Modifier
                        .offset(ML.u, MT.u)
                        .size(BODY_W.u, BODY_H.u)
                        .semantics { contentDescription = actionLabel }
                        .clickable(remember { MutableInteractionSource() }, null, role = Role.Button) {
                            exit(true)
                        },
                )

                // 6. Close target placed on top of body target.
                Box(
                    Modifier
                        .offset((BODY_W - 48f + ML).u, (-4f + MT).u)
                        .size(48.u, 44.u)
                        .semantics { contentDescription = "Cerrar el aviso" }
                        .clickable(remember { MutableInteractionSource() }, null, role = Role.Button) {
                            exit(false)
                        },
                )
            }
        }
    }
}
