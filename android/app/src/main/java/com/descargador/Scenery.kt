package com.descargador

import android.graphics.Bitmap
import android.graphics.BitmapShader
import android.graphics.Canvas
import android.graphics.LinearGradient
import android.graphics.Matrix
import android.graphics.Paint
import android.graphics.RectF
import android.graphics.Shader
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.toArgb

/**
 * Places of the exported pictures, in units. Only the parts with a drawing are pictures; the rest of
 * each panel is painted here, because a picture of the whole screen takes 13 MB of memory.
 */
object Scenery {
    const val ART = 2.5f // pixels per unit of the exported art

    /** First and last row of the picture of each panel, whose border is at 310. As in tools/mobile_assets.py. */
    private val PANEL = mapOf(
        "rias" to (254f to 482f), "riyo" to (278f to 332f), "rebecca" to (258f to 358f), "maka" to (18f to 352f), "schooldays" to (102f to 374f),
    )

    /** Place of the decoration of the lower edge, measured from the lower left corner. As in tools/mobile_assets.py. */
    val FOOT = mapOf(
        "rias" to RectF(0f, -252f, 280f, 0f), "riyo" to RectF(252f, -170f, 480f, 0f), "schooldays" to RectF(0f, -88f, 86f, 0f),
        "lain" to RectF(0f, -366f, 344f, 0f),
    )
    private val smooth = Paint(Paint.FILTER_BITMAP_FLAG or Paint.ANTI_ALIAS_FLAG)

    /** Panel from its picture down to [bottom], on a canvas measured in units. */
    fun panel(canvas: Canvas, edition: Edition, art: Bitmap, damask: Bitmap?, bottom: Float) {
        val (start, end) = PANEL.getValue(edition.key)
        val body = end - 1 // a little below the picture, so there is no line between both
        val paint = Paint().apply { color = edition.sheet.toArgb() }
        fun fill() = canvas.drawRect(0f, body, 480f, bottom, paint)
        if (edition.key == "rias" && damask != null) {
            paint.shader = LinearGradient(0f, 0f, 0f, 1110f, 0xFF2F0B17.toInt(), 0xFF0B0407.toInt(), Shader.TileMode.CLAMP)
            fill()
            paint.isFilterBitmap = true
            paint.shader = BitmapShader(damask, Shader.TileMode.REPEAT, Shader.TileMode.REPEAT)
                .apply { setLocalMatrix(Matrix().apply { setScale(1 / ART, 1 / ART) }) }
        }
        fill()
        if (edition.key == "schooldays") { // ruled page of a notebook
            paint.color = mix(edition.sheet, Color(0xFF9DB3D6), .24f).toArgb()
            for (line in 371..bottom.toInt() step 27) canvas.drawRect(0f, line.toFloat(), 480f, line + .8f, paint)
            paint.color = mix(edition.sheet, edition.accent, .4f).toArgb()
            canvas.drawRect(467f, body, 467.8f, bottom, paint)
        }
        canvas.drawBitmap(art, null, RectF(0f, start, 480f, end), smooth)
    }
}
