package com.descargador

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.size
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.drawBehind
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Rect
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.StrokeJoin
import androidx.compose.ui.graphics.drawscope.DrawScope
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.drawscope.rotate
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import kotlin.math.cos
import kotlin.math.sin

/** Signs of the buttons without text, drawn here so that they need no pictures. */
enum class Glyph(val description: String) {
    GEAR("Ajustes"), FOLDER("Mis descargas"), CLOSE("Cerrar"), CLEAR("Borrar el link"),
    BACK("Volver"), PLAY("Reproducir"), PAUSE("Pausar"), NEXT("Siguiente"), PREVIOUS("Anterior"), FAST("Velocidad"),
    LOCK("Bloquear la pantalla"), UNLOCK("Desbloquear la pantalla"), TURN("Girar la pantalla"),
    FILL("Llenar la pantalla"), FIT("Ver el video completo"), WINDOW("Ventana pequeña"), MORE("Más opciones"),
    REPEAT("Repetir"), REPEAT_ONE("Repetir este"), SOUND("Volumen"), SUN("Brillo"),
    NOTE("Música"), MORE_VERT("Más opciones"),
}

@Composable
fun GlyphButton(
    glyph: Glyph, modifier: Modifier = Modifier, colour: Color = LocalEdition.current.muted, enabled: Boolean = true, onClick: () -> Unit,
) = Spacer(
    modifier.size(44.u).clickable(enabled = enabled, role = Role.Button, onClick = onClick)
        .semantics { contentDescription = glyph.description }
        .drawBehind { glyph(glyph, if (enabled) colour else colour.copy(alpha = .35f)) },
)

/** A sign that cannot be pressed. */
@Composable
fun GlyphMark(glyph: Glyph, colour: Color, modifier: Modifier = Modifier) = Spacer(modifier.size(44.u).drawBehind { glyph(glyph, colour) })

/** [glyph] in the middle of the area, which measures 44 by 44. */
fun DrawScope.glyph(glyph: Glyph, colour: Color) {
    val n = size.minDimension / if (glyph == Glyph.CLEAR) 66 else 44
    fun at(x: Number, y: Number) = center + Offset(x.toFloat() * n, y.toFloat() * n)
    fun line(width: Number = 2.6f) = Stroke(width.toFloat() * n, cap = StrokeCap.Round, join = StrokeJoin.Round)
    fun shape(vararg points: Pair<Number, Number>, open: Boolean = false) = Path().apply {
        points.forEachIndexed { index, (x, y) -> at(x, y).let { if (index == 0) moveTo(it.x, it.y) else lineTo(it.x, it.y) } }
        if (!open) close()
    }

    /** Filled, with the corners a little round. */
    fun solid(vararg points: Pair<Number, Number>) = shape(*points).let {
        drawPath(it, colour)
        drawPath(it, colour, style = line(1.6f))
    }

    fun arc(x: Number, y: Number, radius: Number, start: Number, sweep: Number, width: Number = 2.6f) = Rect(at(x, y), radius.toFloat() * n).let {
        drawArc(colour, start.toFloat(), sweep.toFloat(), false, it.topLeft, it.size, style = line(width))
    }

    fun frame(left: Number, top: Number, right: Number, bottom: Number, round: Number = 2.5f) = drawRoundRect(
        colour, at(left, top), Size((right.toFloat() - left.toFloat()) * n, (bottom.toFloat() - top.toFloat()) * n),
        CornerRadius(round.toFloat() * n), line(),
    )
    when (glyph) {
        Glyph.GEAR -> {
            repeat(8) {
                val a = it * Math.PI / 4
                val way = Offset(cos(a).toFloat(), sin(a).toFloat())
                drawLine(colour, center + way * (7 * n), center + way * (11.5f * n), 4.4f * n)
            }
            drawCircle(colour, 6.3f * n, style = Stroke(5 * n))
        }
        Glyph.FOLDER -> drawPath(shape(-11 to 8, -11 to -8, -3 to -8, 0 to -5, 11 to -5, 11 to 8), colour, style = line())
        Glyph.CLOSE, Glyph.CLEAR -> for (way in listOf(1, -1)) drawLine(colour, at(-8, -8 * way), at(8, 8 * way), 3 * n, StrokeCap.Round)
        Glyph.BACK -> drawPath(shape(5 to -9, -5 to 0, 5 to 9, open = true), colour, style = line(3))
        Glyph.PLAY -> solid(-6 to -10, 11 to 0, -6 to 10)
        Glyph.PAUSE -> for (x in listOf(-8, 3)) solid(x to -9, x + 5 to -9, x + 5 to 9, x to 9)
        Glyph.NEXT, Glyph.PREVIOUS -> {
            val way = if (glyph == Glyph.NEXT) 1 else -1
            solid(-8 * way to -8, 4 * way to 0, -8 * way to 8)
            drawLine(colour, at(8 * way, -8), at(8 * way, 8), 3.4f * n, StrokeCap.Round)
        }
        Glyph.FAST -> for (x in listOf(-10, 1)) solid(x to -7, x + 9 to 0, x to 7)
        Glyph.LOCK, Glyph.UNLOCK -> {
            frame(-8, -1, 8, 10)
            arc(0, -4, 5, 180, if (glyph == Glyph.LOCK) 180 else 130)
            for (x in if (glyph == Glyph.LOCK) listOf(-5, 5) else listOf(-5)) drawLine(colour, at(x, -4), at(x, -1), 2.6f * n)
        }
        Glyph.TURN -> {
            rotate(45f) { frame(-5, -9, 5, 9) }
            for (start in listOf(-75, 105)) arc(0, 0, 14, start, 60, 2.2f)
        }
        Glyph.FILL, Glyph.FIT -> for (x in listOf(-1, 1)) for (y in listOf(-1, 1)) {
            // Corners that open outwards, or inwards to see everything.
            val (far, near) = if (glyph == Glyph.FILL) 10 to 4 else 4 to 10
            drawPath(shape(near * x to far * y, far * x to far * y, far * x to near * y, open = true), colour, style = line())
        }
        Glyph.WINDOW -> {
            frame(-12, -9, 12, 9)
            solid(2 to 1, 8 to 1, 8 to 5, 2 to 5)
        }
        Glyph.MORE -> for (x in listOf(-9, 0, 9)) drawCircle(colour, 2.6f * n, at(x, 0))
        Glyph.REPEAT, Glyph.REPEAT_ONE -> {
            drawPath(shape(-11 to 1, -11 to -6, 9 to -6, open = true), colour, style = line())
            drawPath(shape(11 to -1, 11 to 6, -9 to 6, open = true), colour, style = line())
            solid(7 to -9, 11 to -6, 7 to -3)
            solid(-7 to 3, -11 to 6, -7 to 9)
            if (glyph == Glyph.REPEAT_ONE) drawLine(colour, at(0, -2), at(0, 2), 2.6f * n, StrokeCap.Round)
        }
        Glyph.SOUND -> {
            solid(-12 to -4, -7 to -4, -1 to -9, -1 to 9, -7 to 4, -12 to 4)
            arc(0, 0, 6, -45, 90)
            arc(0, 0, 11, -45, 90)
        }
        Glyph.SUN -> {
            drawCircle(colour, 5 * n)
            repeat(8) {
                val a = it * Math.PI / 4
                val way = Offset(cos(a).toFloat(), sin(a).toFloat())
                drawLine(colour, center + way * (8.5f * n), center + way * (12 * n), 2.6f * n, StrokeCap.Round)
            }
        }
        Glyph.NOTE -> {
            drawLine(colour, at(-2, 7), at(-2, -9), 2.6f * n, StrokeCap.Round)
            drawLine(colour, at(10, 5), at(10, -11), 2.6f * n, StrokeCap.Round)
            solid(-2 to -10, 10 to -12, 10 to -7, -2 to -5)
            drawOval(colour, at(-10, 4), Size(9f * n, 7f * n))
            drawOval(colour, at(2, 2), Size(9f * n, 7f * n))
        }
        Glyph.MORE_VERT -> for (y in listOf(-9, 0, 9)) drawCircle(colour, 2.6f * n, at(0, y))
    }
}
