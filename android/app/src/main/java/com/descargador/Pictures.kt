package com.descargador

import android.content.Context
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Canvas
import android.graphics.ImageDecoder
import android.graphics.Paint
import android.graphics.Rect
import android.graphics.RectF
import android.graphics.Typeface
import android.graphics.drawable.Drawable
import androidx.compose.foundation.Image
import androidx.compose.foundation.layout.Spacer
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.State
import androidx.compose.runtime.derivedStateOf
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.drawBehind
import androidx.compose.ui.graphics.FilterQuality
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.graphics.toArgb
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.IntOffset
import androidx.compose.ui.unit.IntSize
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import java.lang.ref.WeakReference
import java.nio.ByteBuffer

/** Art exported from the desktop editions, kept in `assets/art`. */
object Pictures {
    /** Only what some screen is using stays in memory. */
    private val shown = HashMap<String, WeakReference<ImageBitmap>>()

    fun cached(name: String): ImageBitmap? = synchronized(shown) { shown[name]?.get() }

    /** For the screen: its pixels live only in the graphics memory, without a second copy in the app. */
    fun load(context: Context, name: String): ImageBitmap? = cached(name) ?: runCatching {
        ImageDecoder.decodeBitmap(ImageDecoder.createSource(context.assets, "art/$name")) { decoder, _, _ ->
            decoder.allocator = ImageDecoder.ALLOCATOR_HARDWARE
        }.asImageBitmap().also { synchronized(shown) { shown[name] = WeakReference(it) } }
    }.getOrNull()

    /** Nothing is decoded with more than [side] pixels: no screen would show them. */
    private fun upTo(side: Int) = ImageDecoder.OnHeaderDecodedListener { decoder, info, _ ->
        val scale = side.toFloat() / maxOf(info.size.width, info.size.height)
        if (scale < 1) decoder.setTargetSize(maxOf(1, (info.size.width * scale).toInt()), maxOf(1, (info.size.height * scale).toInt()))
    }

    /** A picture from the Internet, reduced to [side] pixels. */
    fun small(data: ByteArray, side: Int): ImageBitmap? = runCatching {
        ImageDecoder.decodeBitmap(ImageDecoder.createSource(ByteBuffer.wrap(data)), upTo(side)).asImageBitmap()
    }.getOrNull()

    /** The same to see it whole; a GIF keeps its movement. */
    fun whole(data: ByteArray, side: Int): Drawable? = runCatching {
        ImageDecoder.decodeDrawable(ImageDecoder.createSource(ByteBuffer.wrap(data)), upTo(side))
    }.getOrNull()

    /** To draw it in another picture, for the widget and the notifications. */
    fun decode(context: Context, name: String): Bitmap =
        context.assets.open("art/$name").use { BitmapFactory.decodeStream(it) }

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

/** Current frame of a loop of [frames], one every [period] milliseconds. */
@Composable
fun loopFrame(frames: Int, period: Long = 140): State<Int> =
    remember(frames, period) { derivedStateOf { (Clock.time / period % frames).toInt() } }

/**
 * Animated character: [name] has its [frames] in rows of [columns], one every [period]
 * milliseconds. It is drawn without smoothing, so the pixels stay sharp, and in a layer of its own,
 * so nothing else is drawn again when it moves.
 */
@Composable
fun Sprite(name: String, frames: Int, modifier: Modifier, period: Long = 140, smooth: Boolean = false, columns: Int = frames) {
    val sheet = picture(name)
    val frame by loopFrame(frames, period)
    Spacer(modifier.graphicsLayer {}.drawBehind {
        if (sheet == null) return@drawBehind
        val width = sheet.width / columns
        val height = sheet.height * columns / frames
        drawImage(
            sheet, IntOffset(frame % columns * width, frame / columns * height), IntSize(width, height), IntOffset.Zero,
            IntSize(size.width.toInt(), size.height.toInt()), filterQuality = if (smooth) FilterQuality.Low else FilterQuality.None,
        )
    })
}
