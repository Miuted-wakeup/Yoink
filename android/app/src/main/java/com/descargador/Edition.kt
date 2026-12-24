package com.descargador

import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import kotlin.math.cos
import kotlin.math.min
import kotlin.math.sin
import kotlin.random.Random

fun mix(first: Color, second: Color, amount: Float) = Color(
    first.red + (second.red - first.red) * amount,
    first.green + (second.green - first.green) * amount,
    first.blue + (second.blue - first.blue) * amount,
)

/** One edition: its character and the colours taken from the artwork. Same values as desktop/theme.py. */
class Edition(
    val key: String, val label: String, val series: String,
    val sheet: Color, val accent: Color, val onAccent: Color,
    val particles: List<Color>, val falls: Boolean,
    val spriteFrames: Int, val figureFrames: Int = 0,
    val figure: Pair<Int, Int> = 0 to 0, // size of the full-body sprite
    val light: Boolean = false, val console: Boolean = false,
) {
    val text = if (light) Color(0xFF241A1C) else if (console) Color(0xFFEEE8D5) else Color(0xFFF1ECEC)
    val muted = if (console) Color(0xFF6FB3BB) else mix(text, sheet, .36f)
    val link = if (console) accent else mix(accent, text, if (light) .5f else .42f)
    val line = if (console) Color(0xFF2C6670) else mix(sheet, text, .26f)
    val button = mix(sheet, text, if (light) .07f else .1f)
    val field = if (light) mix(sheet, Color.White, .75f) else mix(sheet, Color.Black, .4f)
    val success = if (light) Color(0xFF1D7A4C) else if (console) Color(0xFF78FFEB) else Color(0xFF7FE0B0)
    val warning = if (light) Color(0xFF8A5A00) else if (console) Color(0xFFF2E800) else Color(0xFFF0D566)
    val error = if (light) Color(0xFFB3152C) else if (console) Color(0xFFFF8A5C) else Color(0xFFFF8D9B)
    val name get() = "$label Edition" + if (series.isEmpty()) "" else " · $series"
}

private fun colours(vararg values: Long) = values.map { Color(it) }

val EDITIONS = listOf(
    Edition("rias", "Rias", "High School DxD", Color(0xFF170A11), Color(0xFFD3213A), Color.White,
        colours(0xFFFF5A6E, 0xFFFFB3A0, 0xFFB8152F), false, 10, 10, 54 to 116),
    Edition("riyo", "Riyo", "Gachiakuta", Color(0xFF211B17), Color(0xFFA4CC3C), Color(0xFF161C06),
        colours(0xFFC4E05A, 0xFFE8734A, 0xFFD9CDBD), true, 16, 16, 170 to 126),
    Edition("rebecca", "Rebecca", "Cyberpunk: Edgerunners", Color(0xFFF7F2DC), Color(0xFFF4D012), Color(0xFF17150A),
        colours(0xFFFFFFFF, 0xFF1C8F96, 0xFFFFF0A0), false, 12, 12, 140 to 106, light = true),
    Edition("maka", "Maka", "Soul Eater", Color(0xFF151D28), Color(0xFFE07A3F), Color(0xFF1F0E04),
        colours(0xFFCFE6F5, 0xFF8FB9D4, 0xFFFFFFFF), true, 6, 6, 140 to 96),
    Edition("schooldays", "School Days", "", Color(0xFFFFFAF3), Color(0xFFB8273A), Color.White,
        colours(0xFFFFFFFF, 0xFFFFD9C9, 0xFFE98A86), true, 16, 16, 88 to 112, light = true),
    Edition("lain", "Lain", "Serial Experiments Lain", Color(0xFF002630), Color(0xFF3CDCC8), Color(0xFF00222B),
        emptyList(), false, 12, console = true),
)

fun edition(key: String) = EDITIONS.firstOrNull { it.key == key } ?: EDITIONS.first()

val LocalEdition = staticCompositionLocalOf { EDITIONS.first() }

val INK = Color(0xFF17110F)

/** Silhouette of buttons, fields and bars; [u] is the size of one unit in pixels. */
fun silhouette(key: String, size: Size, u: Float, inset: Float = 0f): Path {
    val w = size.width - inset * 2
    val h = size.height - inset * 2
    val points = mutableListOf<Pair<Float, Float>>()
    when (key) {
        "rias" -> { // concave corners, like the frame of an old plate
            val r = min(8 * u, h / 4)
            for ((cx, cy, start) in listOf(Triple(0f, 0f, 90), Triple(w, 0f, 180), Triple(w, h, 270), Triple(0f, h, 0))) {
                for (step in 0..6) {
                    val angle = Math.toRadians((start - step * 15).toDouble())
                    points += cx + r * cos(angle).toFloat() to cy + r * sin(angle).toFloat()
                }
            }
        }
        "riyo" -> { // cut by hand
            val random = Random((w / u * 7 + h / u).toInt())
            val bottom = mutableListOf<Pair<Float, Float>>()
            var x = 0f
            while (x < w) {
                points += maxOf(u, x) to random.nextFloat() * 2.2f * u + .4f * u
                bottom += maxOf(u, x) to h - random.nextFloat() * 2.2f * u - .4f * u
                x += (9 + random.nextFloat() * 17) * u
            }
            points += listOf(w - u to 1.5f * u, w - 2.5f * u to h / 2, w - u to h - 1.5f * u)
            points += bottom.reversed()
            points += 2.5f * u to h / 2
        }
        "rebecca" -> {
            val cut = min(11 * u, h * .32f)
            points += listOf(cut to 0f, w to 0f, w to h - cut, w - cut to h, 0f to h, 0f to cut)
        }
        "maka" -> {
            val lean = min(8 * u, h * .2f)
            points += listOf(lean to 0f, w to 0f, w - lean to h, 0f to h)
        }
        "lain" -> points += listOf(0f to 0f, w to 0f, w to h, 0f to h)
        else -> {
            val r = min(8 * u, h / 2)
            for ((cx, cy, start) in listOf(Triple(w - r, r, 270), Triple(w - r, h - r, 0), Triple(r, h - r, 90), Triple(r, r, 180))) {
                for (angle in start..start + 90 step 15) {
                    val a = Math.toRadians(angle.toDouble())
                    points += cx + r * cos(a).toFloat() to cy + r * sin(a).toFloat()
                }
            }
        }
    }
    return Path().apply {
        points.forEachIndexed { index, (x, y) -> if (index == 0) moveTo(x + inset, y + inset) else lineTo(x + inset, y + inset) }
        close()
    }
}
