package com.descargador

import android.content.Context
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.BitmapRegionDecoder
import android.graphics.Canvas
import android.graphics.LinearGradient
import android.graphics.Paint
import android.graphics.Path
import android.graphics.PorterDuff
import android.graphics.PorterDuffXfermode
import android.graphics.Rect
import android.graphics.RectF
import android.graphics.Shader
import android.graphics.Typeface
import android.os.Build
import android.text.TextPaint
import android.text.TextUtils
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.asAndroidPath
import androidx.compose.ui.graphics.toArgb
import kotlin.math.max
import kotlin.math.min
import kotlin.math.roundToInt

/** What the widget says; [percent] is null without a download and negative while it is unknown. */
data class WidgetState(val title: String, val line: String, val short: String, val percent: Float? = null, val tone: Tone = Tone.QUIET) {
    enum class Tone { QUIET, SUCCESS, ERROR }
}

/**
 * Places of a widget of [width]x[height] dp, in units. The frames are made of tiles of 120 units,
 * so the width is always a multiple of it and a unit measures about the same on every size.
 */
class WidgetPlan(val edition: Edition, width: Float, height: Float, density: Float) {
    val w = max(2, (width / .71f / 120).roundToInt()) * 120f

    /** Pixels of one unit on the screen. */
    val unit = width * density / w
    val h = height * density / unit
    val small = w < 330
    val strip = h < 160

    /** Height of the panel below the artwork. */
    val body = when { strip -> h; small -> 118f; else -> 152f }
    private val console = edition.console
    val scale = when { strip -> ((h - 36) / 118).coerceIn(.4f, .8f); small -> .78f; else -> min(.8f, w / 600) }

    /** Middle and floor of the character. */
    val middle = when { strip -> if (small) 64f else 76f; small && console -> w / 2; small -> 78f; else -> w * .21f }
    val floor = when { strip -> h / 2 + 59 * scale; small -> h - 101; else -> h - 21 }

    val figure: RectF = if (console) {
        val tall = when { strip -> h - 34; small -> min(130f, h - 124); else -> minOf(166f, h - 40, (w * .4f - 32) / .926f) }.coerceAtLeast(40f)
        val wide = tall * .926f
        val top = if (small && !strip) floor - tall else (h - tall) / 2
        RectF(middle - wide / 2, top, middle + wide / 2, top + tall)
    } else {
        val size = scale * if (edition.key == "riyo") .86f else 1f
        val (wide, tall) = edition.figure.let { (a, b) -> a * size to b * size }
        val centre = middle + if (edition.key == "maka") 26 * scale else 0f
        val left = max(16f, centre - wide / 2)
        RectF(left, floor - 2 - tall, left + wide, floor - 2)
    }

    /** Text and progress; the smallest widget only has room for the button. */
    val status: RectF? = when {
        strip && small -> null
        strip -> RectF(w * .32f, h / 2 - 30, w - 190, h / 2 + 30)
        small -> RectF(24f, h - 97, w - 24, h - 69)
        console -> RectF(w * .4f, 28f, w - 26, h - 72)
        else -> RectF(w * .4f, h - 131, w - 26, h - 71)
    }

    /** Button for the copied link and, next to it, the one that opens the last file. */
    fun buttons(last: Boolean): Pair<RectF, RectF?> = when {
        strip && small -> RectF(114f, h / 2 - 23, w - 22, h / 2 + 23) to null
        strip -> RectF(w - 178, h / 2 - 25, w - 26, h / 2 + 25) to null
        small -> RectF(24f, h - 64, w - 24, h - 22) to null
        last -> RectF(w * .4f, h - 64, w - 96, h - 22) to RectF(w - 88, h - 64, w - 26, h - 22)
        else -> RectF(w * .4f, h - 64, w - 26, h - 22) to null
    }
}

/** Draws the widget with the art of the app; a launcher only receives finished pictures. */
object WidgetArt {
    private const val ART = Scenery.ART
    private const val CORNER = 60
    private const val TILE = 120

    /** Point of each artwork that has to be seen: the eyes of the character. */
    private val FOCUS = mapOf(
        "rias" to (.51f to .29f), "riyo" to (.60f to .47f), "rebecca" to (.45f to .37f),
        "maka" to (.63f to .40f), "schooldays" to (.70f to .34f),
    )
    private val smooth = Paint(Paint.FILTER_BITMAP_FLAG or Paint.ANTI_ALIAS_FLAG)

    /** Everything that does not move: artwork, panel, frame and buttons. */
    fun scene(context: Context, plan: WidgetPlan, last: Boolean): Bitmap {
        val edition = plan.edition
        val scale = min(plan.unit, ART)
        val image = Bitmap.createBitmap((plan.w * scale).roundToInt(), (plan.h * scale).roundToInt(), Bitmap.Config.ARGB_8888)
        val canvas = Canvas(image)
        canvas.save()
        canvas.scale(scale, scale)
        canvas.clipPath(Path().apply { addRoundRect(RectF(7f, 7f, plan.w - 7, plan.h - 7), 14f, 14f, Path.Direction.CW) })
        canvas.drawColor(edition.sheet.toArgb())
        if (edition.console) terminal(context, canvas, plan) else scenery(context, canvas, plan)
        canvas.restore()
        frame(context, canvas, edition.key, image.width, image.height, scale)
        canvas.scale(scale, scale)
        val (paste, open) = plan.buttons(last)
        button(context, canvas, edition, paste, "Pegar link", true)
        if (open != null) button(context, canvas, edition, open, "Ver", false)
        return image
    }

    private fun scenery(context: Context, canvas: Canvas, plan: WidgetPlan) {
        val key = plan.edition.key
        val line = plan.h - plan.body // where the artwork ends
        if (!plan.strip) {
            val (x, y) = FOCUS.getValue(key)
            val tall = line + 32
            val zoom = max(if (plan.small) .62f else plan.w / 480, tall / 460)
            val left = ((if (plan.small) .62f else .5f) * plan.w - x * 480 * zoom).coerceIn(plan.w - 480 * zoom, 0f)
            val top = (8 + (line - 8) * .56f - y * 460 * zoom).coerceIn(tall - 460 * zoom, 0f)
            piece(context, canvas, "hero_$key.webp", RectF(0f, 0f, plan.w, tall), left, top, zoom)
        }
        val zoom = if (plan.small) .75f else plan.w / 480
        val start = if (plan.small && (key == "rias" || key == "riyo")) -60f else 0f
        // The panel of the app has its border 310 units below its top.
        val top = if (plan.strip) -400 * zoom else line - 310 * zoom
        canvas.save()
        canvas.translate(start, top)
        canvas.scale(zoom, zoom)
        val damask = if (key == "rias") Pictures.decode(context, "damask.webp") else null
        Scenery.panel(canvas, plan.edition, Pictures.decode(context, "panel_$key.webp"), damask, (plan.h - top) / zoom)
        canvas.restore()
        if (!plan.strip) {
            if (!plan.small && key in setOf("rias", "riyo", "schooldays")) {
                // Its drawing starts higher than there is room for, so it comes in softly.
                val area = RectF(0f, line + 20, plan.w, plan.h)
                canvas.saveLayer(area, null)
                val foot = Scenery.FOOT.getValue(key)
                piece(context, canvas, "foot_$key.webp", area, foot.left * zoom, plan.h + foot.top * zoom, zoom)
                canvas.drawRect(area, Paint().apply {
                    shader = LinearGradient(0f, area.top, 0f, area.top + 60, 0, Color.Black.toArgb(), Shader.TileMode.CLAMP)
                    xfermode = PorterDuffXfermode(PorterDuff.Mode.DST_IN)
                })
                canvas.restore()
            }
        }
        val emblem = Pictures.decode(context, "backdrop_$key.webp")
        val size = plan.scale * if (plan.small) .8f else .88f
        val wide = emblem.width / ART * size
        val tall = emblem.height / ART * size
        val x = plan.middle - if (key == "maka") 32 * plan.scale else 0f
        canvas.save()
        canvas.clipRect(15f, 15f, plan.w - 15, plan.h - 15)
        canvas.drawBitmap(emblem, null, RectF(x - wide / 2, plan.floor - tall, x + wide / 2, plan.floor), smooth)
        canvas.restore()
    }

    /** Dark screen with the monitors of the series behind the text. */
    private fun terminal(context: Context, canvas: Canvas, plan: WidgetPlan) {
        val zoom = max(plan.w / 480, plan.h / 340)
        piece(context, canvas, "foot_lain.webp", RectF(0f, 0f, plan.w, plan.h), 0f, (640 + Scenery.FOOT.getValue("lain").top - 285) * zoom, zoom)
        val dark = Paint().apply { color = Color.Black.copy(alpha = .2f).toArgb() }
        var y = 0f
        while (y < plan.h) {
            canvas.drawRect(0f, y, plan.w, y + 1, dark)
            y += 3
        }
    }

    /** Part of an exported picture: [area] is what is drawn of it when its corner is at [left], [top]. */
    private fun piece(context: Context, canvas: Canvas, name: String, area: RectF, left: Float, top: Float, zoom: Float) {
        val k = ART / zoom
        val decoder = context.assets.open("art/$name").use {
            if (Build.VERSION.SDK_INT >= 31) BitmapRegionDecoder.newInstance(it)
            else @Suppress("DEPRECATION") BitmapRegionDecoder.newInstance(it, false)
        } ?: return
        val source = Rect(
            ((area.left - left) * k).toInt(), ((area.top - top) * k).toInt(),
            ((area.right - left) * k).roundToInt(), ((area.bottom - top) * k).roundToInt(),
        )
        if (source.intersect(0, 0, decoder.width, decoder.height)) {
            val target = RectF(left + source.left / k, top + source.top / k, left + source.right / k, top + source.bottom / k)
            canvas.drawBitmap(decoder.decodeRegion(source, null), null, target, smooth)
        }
        decoder.recycle()
    }

    /** Textured border: the corners as they are and the sides with as many tiles as they need. */
    private fun frame(context: Context, canvas: Canvas, key: String, width: Int, height: Int, scale: Float) {
        val art = Pictures.decode(context, "frame_$key.webp")
        val corner = (CORNER * ART).toInt()
        val tile = (TILE * ART).toInt()

        /** Stretches of one direction, as pairs of what is read and where it is drawn. */
        fun stretches(length: Int, whole: Int): List<Pair<IntRange, IntRange>> {
            // A low widget only takes the outer part of the corners.
            val side = min((CORNER * scale).roundToInt(), length / 2)
            val cut = min((side / scale * ART).roundToInt(), corner)
            val room = length - 2 * side
            val count = if (room < 2) 0 else max(1, (room / (TILE * scale)).roundToInt())
            val kinds = (whole - 2 * corner) / tile
            val tiles = List(count) {
                val from = corner + it % kinds * tile
                (from..from + tile) to (side + room * it / count..side + room * (it + 1) / count)
            }
            return listOf((0..cut) to (0..side)) + tiles + listOf((whole - cut..whole) to (length - side..length))
        }

        val across = stretches(width, art.width)
        val down = stretches(height, art.height)
        down.forEachIndexed { row, (sy, ty) ->
            across.forEachIndexed { column, (sx, tx) ->
                if (row == 0 || row == down.lastIndex || column == 0 || column == across.lastIndex) canvas.drawBitmap(
                    art, Rect(sx.first, sy.first, sx.last, sy.last), Rect(tx.first, ty.first, tx.last, ty.last), smooth,
                )
            }
        }
    }

    private fun button(context: Context, canvas: Canvas, edition: Edition, area: RectF, label: String, main: Boolean) {
        val solid = main || edition.console
        val fill = if (main) edition.accent else if (edition.console) mix(edition.sheet, edition.accent, .55f) else edition.button
        val shape = silhouette(edition.key, Size(area.width(), area.height()), 1f, .5f).asAndroidPath()
        val paint = Paint(Paint.ANTI_ALIAS_FLAG)
        canvas.save()
        canvas.translate(area.left, area.top)
        paint.color = fill.toArgb()
        canvas.drawPath(shape, paint)
        if (main && !edition.console) {
            paint.shader = LinearGradient(0f, 0f, 0f, area.height(), 0, mix(fill, Color.Black, .75f).copy(alpha = .4f).toArgb(), Shader.TileMode.CLAMP)
            canvas.drawPath(shape, paint)
            paint.shader = null
        }
        paint.style = Paint.Style.STROKE
        paint.strokeWidth = 1.3f
        paint.color = (if (main) mix(edition.accent, edition.text, .25f) else edition.line).toArgb()
        canvas.drawPath(shape, paint)
        canvas.restore()
        val text = pen(context, edition, 17f, true).apply {
            color = (if (solid) edition.onAccent else edition.text).toArgb()
            textAlign = Paint.Align.CENTER
        }
        canvas.drawText(label, area.centerX(), area.centerY() - (text.ascent() + text.descent()) / 2, text)
    }

    private fun pen(context: Context, edition: Edition, size: Float, strong: Boolean = false) = TextPaint(Paint.ANTI_ALIAS_FLAG).apply {
        typeface = if (edition.console) context.resources.getFont(R.font.meslo) else Typeface.create(Typeface.DEFAULT, if (strong) 600 else 400, false)
        textSize = if (edition.console) size * .9f else size
    }

    /** Text and progress, the only part that changes during a download. */
    fun status(context: Context, plan: WidgetPlan, state: WidgetState): Bitmap? {
        val area = plan.status ?: return null
        val edition = plan.edition
        val image = Bitmap.createBitmap((area.width() * plan.unit).roundToInt(), (area.height() * plan.unit).roundToInt(), Bitmap.Config.ARGB_8888)
        val canvas = Canvas(image)
        canvas.scale(plan.unit, plan.unit)
        val width = area.width()
        val tone = when (state.tone) {
            WidgetState.Tone.SUCCESS -> edition.success
            WidgetState.Tone.ERROR -> edition.error
            WidgetState.Tone.QUIET -> edition.muted
        }

        fun write(text: String, y: Float, size: Float, colour: Color, strong: Boolean = false, centred: Boolean = false) {
            val pen = pen(context, edition, size, strong).apply { color = colour.toArgb() }
            val shown = TextUtils.ellipsize(text, pen, width, TextUtils.TruncateAt.END).toString()
            canvas.drawText(shown, if (centred) (width - pen.measureText(shown)) / 2 else 0f, y, pen)
        }

        if (plan.small) {
            write(state.short, 13f, 14f, if (state.tone == WidgetState.Tone.QUIET) edition.text else tone, centred = true)
            state.percent?.let { bar(context, canvas, edition, RectF(0f, 19f, width, if (edition.console) 26f else 28f), it, false) }
            return image
        }
        var y = 0f
        if (edition.console && !plan.strip) {
            // The command and its answer, like any other line of the console.
            val prompt = pen(context, edition, 15f).apply { color = edition.accent.toArgb() }
            canvas.drawText("wired> ", 0f, 16f, prompt)
            val typed = prompt.measureText("wired> ")
            prompt.color = Color(0xFFF2E800).toArgb()
            canvas.drawText(if (state.percent == null) "pegar" else "descargar", typed, 16f, prompt)
            y = 26f
        }
        write(state.title, y + 18, 18f, edition.text, true)
        write(if (plan.strip && state.tone == WidgetState.Tone.ERROR) state.short else state.line, y + 38, 14f, tone)
        val percent = state.percent
        if (percent != null) bar(context, canvas, edition, RectF(0f, y + 49, width, y + 59), percent)
        else if (edition.console) write("_", y + 56, 15f, edition.accent)
        else {
            val art = Pictures.decode(context, "divider_${edition.key}.webp")
            val shown = min(art.width / ART, width)
            val from = if (edition.key == "rebecca" || edition.key == "schooldays") art.width - (shown * ART).toInt() else 0
            canvas.drawBitmap(art, Rect(from, 0, from + (shown * ART).toInt(), art.height), RectF(0f, y + 46, shown, y + 60), smooth)
        }
        return image
    }

    /** [number] writes the percent after the bar of the console. */
    private fun bar(context: Context, canvas: Canvas, edition: Edition, area: RectF, percent: Float, number: Boolean = true) {
        val part = percent.coerceIn(0f, 100f) / 100
        if (edition.console) {
            val pen = pen(context, edition, 14f)
            val cells = ((area.width() - pen.measureText(if (number) "[] 100 %" else "[]")) / pen.measureText("-")).toInt().coerceAtLeast(4)
            var x = area.left
            fun type(text: String, colour: Color) {
                pen.color = colour.toArgb()
                canvas.drawText(text, x, area.bottom, pen)
                x += pen.measureText(text)
            }
            type("[", edition.text)
            repeat(cells) { cell ->
                val on = cell < (cells * part).roundToInt()
                type(if (on) "■" else "-", if (on) CONSOLE_BAR[if (cell < cells / 2) 0 else if (cell < cells * 8 / 10) 1 else 2] else edition.muted)
            }
            type("]" + if (!number) "" else if (percent >= 0) " ${percent.toInt()} %" else " ···", edition.text)
            return
        }
        val shape = silhouette(edition.key, Size(area.width(), area.height()), 1f, .5f).asAndroidPath()
        val paint = Paint(Paint.ANTI_ALIAS_FLAG)
        canvas.save()
        canvas.translate(area.left, area.top)
        paint.color = edition.field.toArgb()
        canvas.drawPath(shape, paint)
        canvas.save()
        canvas.clipRect(0f, 0f, area.width() * part, area.height())
        paint.color = edition.accent.toArgb()
        canvas.drawPath(shape, paint)
        canvas.restore()
        paint.style = Paint.Style.STROKE
        paint.strokeWidth = 1.2f
        paint.color = edition.line.toArgb()
        canvas.drawPath(shape, paint)
        canvas.restore()
    }
}
