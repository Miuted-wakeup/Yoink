package com.descargador

import android.content.Context
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Canvas
import android.graphics.Paint
import android.graphics.Rect
import android.graphics.RectF
import android.graphics.Typeface
import android.provider.Settings as SystemSettings
import android.util.LruCache
import androidx.compose.foundation.Image
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.State
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.produceState
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.drawBehind
import androidx.compose.ui.graphics.FilterQuality
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.graphics.toArgb
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.IntOffset
import androidx.compose.ui.unit.IntSize
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.withContext

/** Art exported from the desktop editions, kept in `assets/art`. */
object Pictures {
    private val cache = object : LruCache<String, ImageBitmap>(48 * 1024) {
        override fun sizeOf(key: String, value: ImageBitmap) = value.width * value.height * 4 / 1024
    }
    private val strips = HashMap<String, List<ImageBitmap>>()

    fun cached(name: String): ImageBitmap? = cache.get(name)

    fun load(context: Context, name: String): ImageBitmap? = cache.get(name) ?: runCatching {
        decode(context, name).asImageBitmap().also { cache.put(name, it) }
    }.getOrNull()

    private fun decode(context: Context, name: String): Bitmap =
        context.assets.open("art/$name").use { BitmapFactory.decodeStream(it) }

    /** Frames of a horizontal strip, one of every [step]. */
    fun strip(context: Context, name: String, frames: Int, step: Int = 1): List<ImageBitmap> = synchronized(strips) {
        strips.getOrPut("$name/$step") {
            val sheet = decode(context, name)
            val width = sheet.width / frames
            (0 until frames step step).map {
                Bitmap.createBitmap(sheet, it * width, 0, width, sheet.height).asImageBitmap()
            }
        }
    }

    private fun sprite(context: Context, edition: Edition): Bitmap {
        val sheet = decode(context, "sprite_${edition.key}.png")
        return Bitmap.createBitmap(sheet, 0, 0, sheet.width / edition.spriteFrames, sheet.height)
    }

    /** Pixel portrait over the colour of the edition, for notifications. */
    fun avatar(context: Context, edition: Edition, size: Int): Bitmap {
        val image = Bitmap.createBitmap(size, size, Bitmap.Config.ARGB_8888)
        val canvas = Canvas(image)
        canvas.drawColor(mix(edition.sheet, edition.accent, .35f).toArgb())
        canvas.drawBitmap(sprite(context, edition), null, Rect(0, 0, size, size), Paint().apply { isFilterBitmap = false })
        return image
    }

    /** Icon of a direct share target: the portrait and what it downloads. */
    fun badge(context: Context, edition: Edition, label: String): Bitmap {
        val size = 432
        val image = Bitmap.createBitmap(size, size, Bitmap.Config.ARGB_8888)
        val canvas = Canvas(image)
        canvas.drawColor(mix(edition.sheet, edition.accent, .3f).toArgb())
        canvas.drawBitmap(sprite(context, edition), null, Rect(112, 66, 320, 274), Paint().apply { isFilterBitmap = false })
        val paint = Paint(Paint.ANTI_ALIAS_FLAG).apply { color = edition.accent.toArgb() }
        canvas.drawRect(RectF(0f, 262f, size.toFloat(), size.toFloat()), paint)
        paint.color = edition.onAccent.toArgb()
        paint.textAlign = Paint.Align.CENTER
        paint.typeface = Typeface.create("sans-serif-condensed", Typeface.BOLD)
        paint.textSize = 74f
        canvas.drawText(label, size / 2f, 334f, paint)
        return image
    }
}

/** Loads the picture outside the main thread; null until it is ready. */
@Composable
fun picture(name: String): ImageBitmap? {
    val context = LocalContext.current
    var ready by remember(name) { mutableStateOf(Pictures.cached(name)) }
    LaunchedEffect(name) {
        if (ready == null) ready = withContext(Dispatchers.IO) { Pictures.load(context, name) }
    }
    return ready
}

@Composable
fun Art(
    name: String, modifier: Modifier = Modifier, scale: ContentScale = ContentScale.FillBounds,
    alignment: Alignment = Alignment.Center, alpha: Float = 1f,
) {
    picture(name)?.let {
        Image(it, null, modifier, alignment, scale, alpha, filterQuality = FilterQuality.Medium)
    }
}

/** False when the user turned animations off in the phone. */
@Composable
fun animated(): Boolean {
    val resolver = LocalContext.current.contentResolver
    return remember { SystemSettings.Global.getFloat(resolver, SystemSettings.Global.ANIMATOR_DURATION_SCALE, 1f) > 0f }
}

/** Number that grows every [period] milliseconds while the composable is visible. */
@Composable
fun ticker(period: Long): State<Int> {
    val tick = remember { mutableIntStateOf(0) }
    val moves = animated()
    LaunchedEffect(period, moves) {
        while (moves) {
            delay(period)
            tick.intValue++
        }
    }
    return tick
}

/** Animated strip drawn without smoothing, so the pixels stay sharp. */
@Composable
fun Sprite(name: String, frames: Int, modifier: Modifier, period: Long = 140, step: Int = 1, smooth: Boolean = false) {
    val context = LocalContext.current
    val strip by produceState<List<ImageBitmap>>(emptyList(), name) {
        value = withContext(Dispatchers.IO) { runCatching { Pictures.strip(context, name, frames, step) }.getOrDefault(emptyList()) }
    }
    val tick = ticker(period)
    androidx.compose.foundation.layout.Box(modifier.drawBehind {
        if (strip.isEmpty()) return@drawBehind
        drawImage(
            strip[tick.value % strip.size], IntOffset.Zero,
            dstSize = IntSize(size.width.toInt(), size.height.toInt()),
            filterQuality = if (smooth) FilterQuality.Low else FilterQuality.None,
        )
    })
}
