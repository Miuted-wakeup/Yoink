package com.descargador

import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.LinearGradient
import android.graphics.Paint
import android.graphics.Rect
import android.graphics.Shader
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.asAndroidPath
import androidx.compose.ui.graphics.drawscope.DrawScope
import androidx.compose.ui.graphics.nativeCanvas
import androidx.compose.ui.graphics.toArgb
import java.lang.ref.WeakReference
import kotlin.math.ceil

/** Only what some screen is using stays in memory. */
private val outlines = HashMap<Any, WeakReference<Bitmap>>()

/**
 * Outline of an edition as a mask, to paint colours or pictures through it.
 *
 * Drawn as a shape, the graphics card smooths it again in every frame, and for curves or uneven cuts it keeps several
 * large pictures only to do that: up to 60 MB for a few buttons. The processor does it once and a mask takes some KB.
 *
 * It has a margin of [edge], goes [inset] pixels inside and is a line of [line] pixels, or filled if there is none.
 */
fun outline(key: String, width: Int, height: Int, unit: Float, edge: Int = 0, inset: Float = 0f, line: Float = 0f): Bitmap {
    val name = listOf(key, width, height, unit, edge, inset, line)
    outlines[name]?.get()?.let { return it }
    val mask = Bitmap.createBitmap(width + 2 * edge, height + 2 * edge, Bitmap.Config.ALPHA_8)
    val pen = Paint(Paint.ANTI_ALIAS_FLAG)
    if (line > 0) {
        pen.style = Paint.Style.STROKE
        pen.strokeWidth = line
        pen.strokeJoin = Paint.Join.ROUND
    }
    val canvas = Canvas(mask)
    canvas.translate(edge.toFloat(), edge.toFloat())
    canvas.drawPath(silhouette(key, Size(width.toFloat(), height.toFloat()), unit, inset).asAndroidPath(), pen)
    outlines.values.removeAll { it.get() == null }
    outlines[name] = WeakReference(mask)
    return mask
}

/** For masks and pixel art: every pixel goes to the screen as it is. */
fun exactPaint() = Paint().apply { isAntiAlias = false; isFilterBitmap = false }

/**
 * Draws a button, field or bar of this [size] with the outline of its edition; what it needs is prepared here, only
 * once. [unit] is the size of one unit in pixels.
 */
fun platePainter(
    key: String, size: Size, unit: Float, fill: Color, line: Color?, weight: Float = 1.3f, shaded: Boolean = false,
): DrawScope.() -> Unit {
    val width = size.width.toInt()
    val height = size.height.toInt()
    val edge = ceil(weight * unit / 2).toInt()
    // Where the sides are straight only the corners are different: the middle is one column that stretches.
    val cap = ceil(14 * unit).toInt()
    val stretches = key != "riyo" && width > 2 * cap
    val whole = if (stretches) 2 * cap + 1 else width
    fun part(from: Int, to: Int, left: Int, right: Int) =
        Rect(from + edge, 0, to + edge, height + 2 * edge) to Rect(left, -edge, right, height + edge)
    val parts = if (!stretches) listOf(part(-edge, width + edge, -edge, width + edge)) else listOf(
        part(-edge, cap, -edge, cap), part(cap, cap + 1, cap, width - cap), part(cap + 1, whole + edge, width - cap, width + edge),
    )
    fun mask(inset: Float, line: Float) = outline(key, whole, height, unit, edge, inset * unit, line * unit)
    fun ink(colour: Color) = exactPaint().apply { color = colour.toArgb() }
    val body = mask(.5f, 0f)
    val layers = buildList {
        add(body to ink(fill))
        if (shaded) add(body to exactPaint().apply {
            isDither = true
            val shade = mix(fill, Color.Black, .75f).copy(alpha = .4f)
            shader = LinearGradient(0f, 0f, 0f, size.height, 0, shade.toArgb(), Shader.TileMode.CLAMP)
        })
        if (line != null) add(mask(.5f, weight) to ink(line))
        if (key == "rias" && shaded) add(mask(4.5f, .9f) to ink(mix(fill, Color.White, .34f)))
    }
    return {
        val canvas = drawContext.canvas.nativeCanvas
        for ((mask, paint) in layers) for ((from, to) in parts) canvas.drawBitmap(mask, from, to, paint)
    }
}
