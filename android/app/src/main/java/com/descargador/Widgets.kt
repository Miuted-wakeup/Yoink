package com.descargador

import android.graphics.Bitmap
import android.graphics.BitmapShader
import android.graphics.Matrix
import android.graphics.Shader
import android.graphics.Typeface
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.interaction.collectIsPressedAsState
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxScope
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.text.BasicText
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.ReadOnlyComposable
import androidx.compose.runtime.derivedStateOf
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.drawBehind
import androidx.compose.ui.draw.drawWithCache
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.asAndroidBitmap
import androidx.compose.ui.graphics.drawscope.drawIntoCanvas
import androidx.compose.ui.graphics.nativeCanvas
import androidx.compose.ui.graphics.StrokeJoin
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.drawscope.clipRect
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.font.Font
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.text.withStyle
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import kotlin.math.abs
import kotlin.math.cos
import kotlin.math.roundToInt
import kotlin.math.sin

/** The screens are laid out on a canvas 480 units wide, like the exported art. */
val LocalUnit = staticCompositionLocalOf { 0.86.dp }

val Number.u: Dp
    @Composable @ReadOnlyComposable get() = LocalUnit.current * toFloat()

val HEAD = FontFamily(Typeface.create("sans-serif-condensed", Typeface.BOLD))
val MONO = FontFamily(Font(R.font.meslo))

@Composable
fun EditionTheme(edition: Edition, content: @Composable () -> Unit) {
    val width = LocalConfiguration.current.screenWidthDp
    CompositionLocalProvider(
        LocalEdition provides edition, LocalUnit provides minOf(width / 480f, 1.2f).dp, content = content,
    )
}

@Composable
fun textStyle(size: Number, color: Color, strong: Boolean = false, head: Boolean = false, align: TextAlign = TextAlign.Start): TextStyle {
    val edition = LocalEdition.current
    val font = with(LocalDensity.current) { size.u.toSp() }
    return TextStyle(
        color = color, fontSize = font, lineHeight = font * 1.3f, textAlign = align,
        fontFamily = if (edition.console) MONO else if (head) HEAD else FontFamily.Default,
        fontWeight = if (strong && !edition.console) FontWeight.SemiBold else FontWeight.Normal,
    )
}

@Composable
fun Label(
    text: String, modifier: Modifier = Modifier, size: Number = 16.5f, color: Color = LocalEdition.current.text,
    strong: Boolean = false, head: Boolean = false, align: TextAlign = TextAlign.Start, lines: Int = 1,
) = BasicText(text, modifier, textStyle(size, color, strong, head, align), maxLines = lines, overflow = TextOverflow.Ellipsis)

// --- Surfaces ---

@Composable
fun Modifier.plate(fill: Color, line: Color?, weight: Float = 1.3f, shaded: Boolean = false): Modifier {
    val key = LocalEdition.current.key
    val unit = LocalUnit.current
    return drawWithCache {
        val paint = platePainter(key, size, unit.toPx(), fill, line, weight, shaded)
        onDrawBehind { paint() }
    }
}

/** Band behind a chosen option. */
@Composable
fun Modifier.highlight(): Modifier {
    val edition = LocalEdition.current
    val u = LocalUnit.current
    if (edition.key != "rias") {
        return plate(mix(edition.sheet, edition.accent, if (edition.key == "rebecca") .6f else .3f), mix(edition.sheet, edition.accent, .75f))
    }
    return drawBehind {
        val fade = Brush.horizontalGradient(listOf(edition.accent.copy(alpha = .67f), edition.accent.copy(alpha = .08f)))
        val edge = Brush.horizontalGradient(listOf(Color(0xAAFF8F94), Color(0x14FF8F94)))
        val thin = u.toPx()
        drawRect(fade)
        drawRect(edge, size = Size(size.width, thin))
        drawRect(edge, Offset(0f, size.height - thin), Size(size.width, thin))
        drawRect(Color(0xFFFF5A68), size = Size(3 * thin, size.height))
    }
}

@Composable
fun PlateButton(label: String, modifier: Modifier, main: Boolean = false, size: Number = 16, enabled: Boolean = true, onClick: () -> Unit) {
    val edition = LocalEdition.current
    val source = remember { MutableInteractionSource() }
    val pressed by source.collectIsPressedAsState()
    val base = if (main || edition.console) edition.accent else edition.button
    val quiet = if (enabled) base else mix(base, edition.sheet, .6f)
    val fill = if (pressed) mix(quiet, if (edition.light && !main) Color.Black else Color.White, .18f) else quiet
    val ink = if (main || edition.console) edition.onAccent else edition.text
    Box(
        modifier.plate(fill, if (main) mix(edition.accent, edition.text, .25f) else edition.line, shaded = main && !edition.console)
            .clickable(source, null, enabled, role = Role.Button, onClick = onClick),
        Alignment.Center,
    ) {
        Label(label, Modifier.padding(horizontal = 6.u), size, if (enabled) ink else ink.copy(alpha = .5f), strong = main, align = TextAlign.Center)
    }
}

/** One of several values; the chosen one is filled with the colour of the edition. */
@Composable
fun Chip(label: String, on: Boolean, modifier: Modifier, size: Number = 14.5f, onClick: () -> Unit) {
    val edition = LocalEdition.current
    Box(
        modifier.plate(if (on) edition.accent else edition.button, if (on) mix(edition.accent, edition.text, .25f) else edition.line)
            .clickable(role = Role.RadioButton, onClick = onClick),
        Alignment.Center,
    ) { Label(label, Modifier.padding(horizontal = 4.u), size, if (on) edition.onAccent else edition.text, strong = on, align = TextAlign.Center) }
}

/** Section title followed by the line of the edition. */
@Composable
fun Section(title: String, modifier: Modifier = Modifier) {
    val edition = LocalEdition.current
    Row(modifier.fillMaxWidth().height(22.u), verticalAlignment = Alignment.CenterVertically) {
        Label(if (edition.console) "// ${title.lowercase()}" else title, size = 15, color = edition.link, head = true)
        Spacer(Modifier.width(12.u))
        if (edition.console) Box(Modifier.weight(1f).height(1.dp).background(edition.line))
        else Art(
            "divider_${edition.key}.webp", Modifier.weight(1f).height(14.u), ContentScale.FillHeight,
            if (edition.key == "rias" || edition.key == "maka") Alignment.CenterStart else Alignment.CenterEnd,
        )
    }
}

/** Option with the mark of the edition: crown, spray cross, chip, soul or drop. */
@Composable
fun OptionRow(label: String, detail: String, on: Boolean, modifier: Modifier = Modifier, onClick: () -> Unit) {
    val edition = LocalEdition.current
    Row(
        modifier.fillMaxWidth().height(45.u).padding(vertical = 2.u)
            .then(if (on) Modifier.highlight() else Modifier)
            .clickable(remember { MutableInteractionSource() }, null, role = Role.Checkbox, onClick = onClick)
            .padding(horizontal = 12.u),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        if (edition.console) Label(if (on) "[x]" else "[ ]", color = edition.warning)
        else Art("mark_${edition.key}_${if (on) "on" else "off"}.webp", Modifier.size(20.u))
        Spacer(Modifier.width(12.u))
        Label(label, Modifier.weight(1f), strong = on)
        Spacer(Modifier.width(8.u))
        Label(detail, size = 13.5f, color = if (on) edition.text else edition.muted)
    }
}

// --- Progress ---

val CONSOLE_BAR = listOf(Color(0xFFF2E800), Color(0xFFF4F1E4), Color(0xFFFF8A1F))

/** Text bar of the console: [■■■■■-----]. */
fun consoleBar(percent: Float, cells: Int, muted: Color): AnnotatedString = buildAnnotatedString {
    val filled = (cells * percent.coerceIn(0f, 100f) / 100).roundToInt()
    append("[")
    repeat(cells) { cell ->
        val colour = if (cell >= filled) muted else CONSOLE_BAR[if (cell < cells / 2) 0 else if (cell < cells * 8 / 10) 1 else 2]
        withStyle(SpanStyle(colour)) { append(if (cell < filled) "■" else "-") }
    }
    append("]")
}

/** Place of the block that goes back and forth, from 0 to 1 in a second and a half. */
private fun sweep() = 1 - abs(Clock.time % 3000 / 1500f - 1)

/** Bar of a download; a block goes back and forth while the total is unknown. */
@Composable
fun Progress(percent: Float, modifier: Modifier = Modifier) {
    val edition = LocalEdition.current
    val unit = LocalUnit.current
    if (percent < 0) Clock.Hold()
    if (edition.console) {
        val cells = 30
        val start by remember { derivedStateOf { (sweep() * (cells - 5)).roundToInt() } }
        val text = if (percent >= 0) consoleBar(percent, cells, edition.muted) else buildAnnotatedString {
            append("[")
            withStyle(SpanStyle(edition.muted)) { append("-".repeat(start)) }
            withStyle(SpanStyle(CONSOLE_BAR[0])) { append("■■■■■") }
            withStyle(SpanStyle(edition.muted)) { append("-".repeat(cells - 5 - start)) }
            append("]")
        }
        BasicText(text, modifier, textStyle(14, edition.text), maxLines = 1)
        return
    }
    Box(modifier.fillMaxWidth().height(15.u).graphicsLayer {}.plate(edition.field, edition.line).drawWithCache {
        val full = platePainter(edition.key, size, unit.toPx(), edition.accent, INK.takeIf { edition.key == "rebecca" || edition.key == "maka" })
        onDrawBehind {
            val block = size.width * .24f
            val start = if (percent >= 0) 0f else sweep() * (size.width - block)
            val end = if (percent >= 0) size.width * percent.coerceIn(0f, 100f) / 100 else start + block
            clipRect(start, 0f, end, size.height) { full() }
        }
    })
}

// --- Scenery ---

fun Modifier.scanlines(unit: Dp) = drawBehind {
    val step = 3 * unit.toPx()
    var y = 0f
    while (y < size.height) {
        drawRect(Color.Black.copy(alpha = .22f), Offset(0f, y), Size(size.width, step / 3))
        y += step
    }
}

/** Panel of the edition from [top] down to the bottom; its border and objects rise above. */
@Composable
fun BoxScope.Panel(top: Dp) {
    val edition = LocalEdition.current
    if (edition.console) {
        val unit = LocalUnit.current
        Box(Modifier.fillMaxSize().padding(top = top).background(edition.sheet).scanlines(unit)) {
            Box(Modifier.fillMaxWidth().height(2.u).background(Color(0xFF2F74C8)))
        }
        return
    }
    val unit = LocalUnit.current
    val art = picture("panel_${edition.key}.webp")?.asAndroidBitmap() ?: return
    val damask = if (edition.key == "rias") picture("damask.webp")?.asAndroidBitmap() ?: return else null
    Canvas(Modifier.fillMaxSize()) {
        val start = top.toPx() - 310 * unit.toPx()
        drawIntoCanvas {
            val canvas = it.nativeCanvas
            canvas.save()
            canvas.translate(0f, start)
            canvas.scale(size.width / 480, unit.toPx())
            Scenery.panel(canvas, edition, art, damask, (size.height - start) / unit.toPx())
            canvas.restore()
        }
    }
}

/** Decoration of the lower edge. */
@Composable
fun BoxScope.Foot() {
    val key = LocalEdition.current.key
    val area = Scenery.FOOT[key] ?: return
    Art("foot_$key.webp", Modifier.align(Alignment.BottomStart).offset(area.left.u).size(area.width().u, area.height().u))
}

/** Full-body sprite in front of the emblem of its series. */
@Composable
fun Mascot(modifier: Modifier = Modifier, scale: Float = 1f) {
    val edition = LocalEdition.current
    val (width, height) = when (edition.key) {
        "rebecca" -> 299 to 66; "riyo", "schooldays" -> 243 to 176; "maka" -> 165 to 176; else -> 176 to 176
    }
    val apart = if (edition.key == "maka") 58 * scale else 0f
    Box(modifier.height((190 * scale).u)) {
        if (edition.console) {
            Sprite("glitch_lain.webp", 24, Modifier.align(Alignment.Center).size((150 * scale).u, (162 * scale).u), 240, true, 6)
            return@Box
        }
        Art(
            "backdrop_${edition.key}.webp",
            Modifier.align(Alignment.TopCenter).offset(x = -apart.u, y = ((if (edition.key == "rebecca") 112 else 4) * scale).u)
                .size((width * scale).u, (height * scale).u),
        )
        val (w, h) = edition.figure
        Sprite(
            "figure_${edition.key}.png", edition.figureFrames,
            Modifier.align(Alignment.TopCenter).offset(x = apart.u, y = ((170 - h) * scale).u).size((w * scale).u, (h * scale).u),
        )
    }
}

/** Buttons to change the edition, each with the pixel portrait of its character. */
@Composable
fun EditionButtons(modifier: Modifier = Modifier, side: Number = 54, onSelect: (Edition) -> Unit) {
    val current = LocalEdition.current
    val pixels = with(LocalDensity.current) { side.u.roundToPx() }
    val mask = remember(current.key, pixels) { outline(current.key, pixels, pixels, pixels / side.toFloat()) }
    Row(modifier.fillMaxWidth()) {
        EDITIONS.forEachIndexed { index, edition ->
            if (index > 0) Spacer(Modifier.weight(1f))
            val on = edition.key == current.key
            val touch = remember { MutableInteractionSource() }
            val pressed by touch.collectIsPressedAsState()
            Box(
                Modifier.size(side.u)
                    .plate(mix(current.sheet, edition.accent, if (on) .35f else .16f), if (on) current.accent else current.line, if (on) 2.6f else 1.2f)
                    .clickable(touch, null, role = Role.Button) { onSelect(edition) }
                    .semantics { contentDescription = "Edición ${edition.label}" },
            ) { Portrait(edition, mask, pressed) }
        }
    }
}

/**
 * Pixel portrait of the character of [edition], painted through the [mask] with the outline of the buttons. Cutting it
 * with the shape itself would make the graphics card smooth that shape again every time the character moves.
 */
@Composable
private fun Portrait(edition: Edition, mask: Bitmap, pressed: Boolean) {
    val sheet = picture("sprite_${edition.key}.png")?.asAndroidBitmap()
    val frame by loopFrame(edition.spriteFrames)
    Spacer(Modifier.fillMaxSize().graphicsLayer {}.drawWithCache {
        val shader = sheet?.let { BitmapShader(it, Shader.TileMode.CLAMP, Shader.TileMode.CLAMP) }
        val paint = exactPaint().also { it.shader = shader }
        val shadow = exactPaint().apply { color = 0x4D000000 }
        val place = Matrix()
        onDrawBehind {
            val canvas = drawContext.canvas.nativeCanvas
            if (shader != null) {
                place.setScale(size.width * edition.spriteFrames / sheet.width, size.height / sheet.height)
                place.postTranslate(-frame * size.width, 0f)
                shader.setLocalMatrix(place)
                canvas.drawBitmap(mask, 0f, 0f, paint)
            }
            if (pressed) canvas.drawBitmap(mask, 0f, 0f, shadow)
        }
    })
}

enum class Glyph(val description: String) { GEAR("Ajustes"), FOLDER("Mis descargas"), CLOSE("Cerrar"), CLEAR("Borrar el link") }

@Composable
fun GlyphButton(glyph: Glyph, modifier: Modifier = Modifier, onClick: () -> Unit) {
    val edition = LocalEdition.current
    val colour = edition.muted
    Box(
        modifier.size(44.u).clickable(role = Role.Button, onClick = onClick)
            .semantics { contentDescription = glyph.description }
            .drawBehind {
                val n = size.width / if (glyph == Glyph.CLEAR) 66 else 44
                val c = size.width / 2
                when (glyph) {
                    Glyph.GEAR -> {
                        repeat(8) {
                            val a = it * Math.PI / 4
                            val way = Offset(cos(a).toFloat(), sin(a).toFloat())
                            drawLine(colour, center + way * (7 * n), center + way * (11.5f * n), 4.4f * n)
                        }
                        drawCircle(colour, 6.3f * n, style = Stroke(5 * n))
                    }
                    Glyph.FOLDER -> {
                        val pen = Stroke(2.6f * n, cap = StrokeCap.Round, join = StrokeJoin.Round)
                        val path = androidx.compose.ui.graphics.Path().apply {
                            moveTo(c - 11 * n, c + 8 * n); lineTo(c - 11 * n, c - 8 * n); lineTo(c - 3 * n, c - 8 * n)
                            lineTo(c, c - 5 * n); lineTo(c + 11 * n, c - 5 * n); lineTo(c + 11 * n, c + 8 * n); close()
                        }
                        drawPath(path, colour, style = pen)
                    }
                    Glyph.CLOSE, Glyph.CLEAR -> for (way in listOf(1f, -1f)) {
                        drawLine(colour, Offset(c - 8 * n, c - 8 * n * way), Offset(c + 8 * n, c + 8 * n * way), 3 * n, StrokeCap.Round)
                    }
                }
            },
    )
}
