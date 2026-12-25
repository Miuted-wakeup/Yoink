package com.descargador

import android.content.Context
import android.content.Intent
import android.content.res.Configuration
import android.media.AudioManager
import android.net.Uri
import android.os.SystemClock
import android.view.SurfaceHolder
import android.view.SurfaceView
import androidx.activity.compose.BackHandler
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.core.tween
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.awaitEachGesture
import androidx.compose.foundation.gestures.awaitFirstDown
import androidx.compose.foundation.gestures.waitForUpOrCancellation
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxScope
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.RowScope
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.displayCutout
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.requiredSize
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.windowInsetsPadding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.produceState
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.hapticfeedback.HapticFeedbackType
import androidx.compose.ui.input.pointer.AwaitPointerEventScope
import androidx.compose.ui.input.pointer.PointerId
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.input.pointer.positionChanged
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalHapticFeedback
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.semantics.ProgressBarRangeInfo
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.onClick
import androidx.compose.ui.semantics.progressBarRangeInfo
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.setProgress
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.IntSize
import androidx.compose.ui.unit.coerceIn
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.max
import androidx.compose.ui.unit.min
import androidx.compose.ui.viewinterop.AndroidView
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import kotlin.math.abs
import kotlin.math.max
import kotlin.math.roundToInt

private const val JUMP = 10 // seconds of the buttons and of the double touch
private const val AWAY = 3500L // the controls leave by themselves after this
private const val PAUSE = 300L // between the two touches of a double one
private val SPEEDS = listOf(.5f, .75f, 1f, 1.25f, 1.5f, 2f)

/** Texts and signs over a video, the same in every edition: what is behind can have any colour. */
val OVER = Color(0xFFF6F2F2)

/** What the last gesture changed, seen for a moment. [level] goes from 0 to 1, if it has one. */
private class Hint(val glyph: Glyph?, val text: String, val level: Float = -1f, val place: Alignment = Alignment.TopCenter)

/** What there is over the video. */
private class Controls {
    var shown by mutableStateOf(true)
    var locked by mutableStateOf(false)
    var more by mutableStateOf(false)
    var full by mutableStateOf(false)
    var hint by mutableStateOf<Hint?>(null)

    /** A finger is changing something. */
    var busy by mutableStateOf(false)

    /** Every touch gives them more time. */
    var touches by mutableIntStateOf(0)

    fun touch() {
        shown = true
        touches++
    }

    fun flip() = if (shown) shown = false else touch()
}

/** Volume of the phone, from 0 to 1. */
private class Loudness(context: Context) {
    private val audio = context.getSystemService(AudioManager::class.java)
    private val most = audio.getStreamMaxVolume(AudioManager.STREAM_MUSIC)
    var level: Float
        get() = audio.getStreamVolume(AudioManager.STREAM_MUSIC).toFloat() / most
        set(value) {
            val step = (value * most).roundToInt()
            if (step != audio.getStreamVolume(AudioManager.STREAM_MUSIC)) runCatching { audio.setStreamVolume(AudioManager.STREAM_MUSIC, step, 0) }
        }
}

@Composable
fun PlayerScreen(player: Player, window: PlayerActivity) {
    val clip = player.clip ?: return
    val edition = LocalEdition.current
    val controls = remember { Controls() }
    val loudness = remember { Loudness(window) }
    val view = LocalView.current
    val sound = clip.kind == "audio"
    val broken = player.problem.isNotEmpty()

    DisposableEffect(player.playing) {
        view.keepScreenOn = player.playing
        onDispose { view.keepScreenOn = false }
    }
    LaunchedEffect(clip, player.shape) { window.fit(clip, player.shape) }
    LaunchedEffect(player.ended) { if (player.ended) controls.touch() }
    LaunchedEffect(controls.shown, controls.touches, controls.more, controls.busy, player.playing) {
        if (controls.shown && player.playing && !controls.more && !controls.busy && !sound) {
            delay(AWAY)
            controls.shown = false
        }
    }
    LaunchedEffect(controls.hint, controls.busy) {
        if (controls.hint != null && !controls.busy) {
            delay(650)
            controls.hint = null
        }
    }
    LaunchedEffect(player.resumed) {
        if (player.resumed > 0) {
            delay(10_000)
            player.forget()
        }
    }
    // The time is only read while somebody sees it; the controls of a sound are always there.
    val seen = (controls.shown || sound) && !window.small
    LaunchedEffect(seen, player.playing) {
        while (seen && player.playing) {
            player.look()
            delay(if (player.duration in 1..60_000) 250 else 500)
        }
    }
    BackHandler(controls.more || controls.locked) { if (controls.more) controls.more = false else controls.touch() }

    Box(Modifier.fillMaxSize().background(if (sound || broken) edition.sheet else Color.Black), Alignment.Center) {
        if (!sound && !broken) Picture(player, controls.full)
        if (window.small) return@Box
        if (sound && !broken) Listening(player, window, controls, loudness, clip)
        else Spacer(Modifier.fillMaxSize().gestures(player, window, controls, loudness))
        when {
            broken -> Broken(player, window, clip)
            controls.locked -> Locked(controls)
            !sound -> AnimatedVisibility(controls.shown, enter = fadeIn(tween(120)), exit = fadeOut(tween(200))) { Watching(player, window, controls, clip) }
        }
        if (player.loading) Opening()
        controls.hint?.let { Shown(it) }
        AnimatedVisibility(controls.more, enter = fadeIn(tween(120)), exit = fadeOut(tween(160))) { More(player, window, controls, loudness, clip) }
    }
}

/** The video, whole or without empty bands. It goes straight to the screen, without the graphics of the app. */
@Composable
private fun Picture(player: Player, full: Boolean) = BoxWithConstraints(Modifier.fillMaxSize(), Alignment.Center) {
    val shape = player.shape
    val (width, height) = if (shape == IntSize.Zero) maxWidth to maxHeight else {
        val across = maxWidth / shape.width
        val down = maxHeight / shape.height
        val pixel = if (full) max(across, down) else min(across, down)
        pixel * shape.width to pixel * shape.height
    }
    AndroidView({ context ->
        SurfaceView(context).apply {
            holder.addCallback(object : SurfaceHolder.Callback {
                override fun surfaceCreated(holder: SurfaceHolder) {
                    player.surface = holder.surface
                }

                override fun surfaceChanged(holder: SurfaceHolder, format: Int, width: Int, height: Int) = Unit

                override fun surfaceDestroyed(holder: SurfaceHolder) {
                    player.surface = null
                }
            })
        }
    }, Modifier.requiredSize(width, height))
}

// --- Gestures ---

private enum class Way { NONE, TOUCH, PINCH, ACROSS, UP }

/** Follows a finger until it leaves. */
private suspend fun AwaitPointerEventScope.follow(finger: PointerId, onMove: (Offset) -> Unit) {
    while (true) {
        val change = awaitPointerEvent().changes.firstOrNull { it.id == finger } ?: return
        if (!change.pressed) return
        if (change.positionChanged()) {
            onMove(change.position)
            change.consume()
        }
    }
}

/**
 * The whole screen is a control: across, the moment of the video; up and down, the volume on the right half and the
 * brightness on the left one; two touches at a side, ten seconds; a finger that stays, twice as fast; and two fingers,
 * fill the screen. A band along the sides is left to the gestures of the phone.
 */
@Composable
private fun Modifier.gestures(player: Player, window: PlayerActivity, controls: Controls, loudness: Loudness): Modifier {
    val scope = rememberCoroutineScope()
    val buzz = LocalHapticFeedback.current
    val touches = remember { Touches(player, controls, scope) }
    return semantics {
        contentDescription = "Video"
        onClick("Mostrar u ocultar los controles") { controls.flip(); true }
    }.pointerInput(player) {
        awaitEachGesture {
            val down = awaitFirstDown()
            if (controls.locked) {
                if (waitForUpOrCancellation() != null) controls.touch()
                return@awaitEachGesture
            }
            touches.arrive(down.position.x / size.width, down.uptimeMillis)
            var way = Way.NONE
            var start = down.position
            withTimeoutOrNull(viewConfiguration.longPressTimeoutMillis) {
                while (way == Way.NONE) {
                    val event = awaitPointerEvent()
                    val change = event.changes.firstOrNull { it.id == down.id }
                    val moved = (change?.position ?: start) - down.position
                    way = when {
                        change == null -> Way.TOUCH
                        event.changes.count { it.pressed } > 1 -> Way.PINCH
                        !change.pressed -> Way.TOUCH
                        moved.getDistance() <= viewConfiguration.touchSlop -> Way.NONE
                        abs(moved.x) > abs(moved.y) -> Way.ACROSS
                        else -> Way.UP
                    }
                    start = change?.position ?: start
                }
            }
            val band = 26.dp.toPx()
            val inside = down.position.x in band..size.width - band && down.position.y in band..size.height - band
            controls.busy = way != Way.TOUCH
            try {
                when {
                    way == Way.TOUCH -> touches.leave()
                    way == Way.PINCH -> pinch(controls)
                    way == Way.NONE -> if (player.playing) {
                        buzz.performHapticFeedback(HapticFeedbackType.LongPress)
                        player.hurry(true)
                        controls.hint = Hint(Glyph.FAST, "2x")
                        follow(down.id) {}
                    }
                    !inside -> follow(down.id) {}
                    way == Way.ACROSS -> if (player.duration > 0) {
                        player.look()
                        val from = player.position
                        val length = player.duration
                        // The whole width goes over a short video, or over a part of a long one.
                        val reach = if (length < 90_000) length else max(90_000, length / 8)
                        follow(down.id) {
                            val to = (from + (it.x - start.x) / size.width * reach).toInt().coerceIn(0, length)
                            player.drag(to)
                            controls.hint = Hint(null, "${if (to < from) "−" else "+"}${clock(abs(to - from))}   ${clock(to)}")
                        }
                    }
                    else -> {
                        val volume = down.position.x > size.width / 2
                        val from = if (volume) loudness.level else window.brightness
                        follow(down.id) {
                            val level = (from - (it.y - start.y) / (size.height * .7f)).coerceIn(0f, 1f)
                            if (volume) loudness.level = level else window.brightness = level
                            controls.hint = Hint(if (volume) Glyph.SOUND else Glyph.SUN, "${(level * 100).roundToInt()} %", level)
                        }
                    }
                }
            } finally {
                player.drop()
                player.hurry(false)
                controls.busy = false
            }
        }
    }
}

/** Two fingers that move apart fill the screen, and together they show the whole video again. */
private suspend fun AwaitPointerEventScope.pinch(controls: Controls) {
    var first = 0f
    while (true) {
        val event = awaitPointerEvent()
        val fingers = event.changes.filter { it.pressed }
        if (fingers.isEmpty()) return
        event.changes.forEach { it.consume() }
        if (fingers.size < 2) continue
        val apart = (fingers[0].position - fingers[1].position).getDistance()
        if (first == 0f) first = apart
        val full = if (apart > first * 1.15f) true else if (apart < first * .87f) false else continue
        if (full != controls.full) {
            controls.full = full
            controls.hint = Hint(if (full) Glyph.FILL else Glyph.FIT, if (full) "Pantalla llena" else "Video completo")
        }
    }
}

/** One touch shows or hides the controls and two at a side jump; each one more jumps again. */
private class Touches(private val player: Player, private val controls: Controls, private val scope: CoroutineScope) {
    private var side = 0
    private var last = 0L
    private var jumps = 0
    private var again = false
    private var waiting: Job? = null

    /** The finger comes to the screen at [time], [where] of its width. */
    fun arrive(where: Float, time: Long) {
        val now = if (where < .36f) -1 else if (where > .64f) 1 else 0
        again = now == side && time - last < if (jumps > 0) 2 * PAUSE else PAUSE
        side = now
        if (again) waiting?.cancel()
    }

    /** It left without moving. */
    fun leave() {
        last = SystemClock.uptimeMillis()
        if (!again) {
            jumps = 0
            waiting = scope.launch { // it may be the first of two
                delay(PAUSE)
                controls.flip()
            }
        } else if (side == 0) {
            last = 0
            player.toggle()
            controls.touch()
        } else if (player.duration > 0) {
            jumps++
            player.jump(side * JUMP)
            controls.hint = Hint(
                null, "${if (side < 0) "−" else "+"}${jumps * JUMP} s", place = if (side < 0) Alignment.CenterStart else Alignment.CenterEnd,
            )
        }
    }
}

// --- Over the video ---

@Composable
private fun Watching(player: Player, window: PlayerActivity, controls: Controls, clip: Clip) = Box(Modifier.fillMaxSize()) {
    val shade = Color.Black.copy(alpha = .8f)
    Spacer(Modifier.fillMaxWidth().height(150.u).background(Brush.verticalGradient(listOf(shade, Color.Transparent))))
    Spacer(Modifier.align(Alignment.BottomCenter).fillMaxWidth().height(210.u).background(Brush.verticalGradient(listOf(Color.Transparent, shade))))
    Row(
        Modifier.fillMaxWidth().windowInsetsPadding(WindowInsets.displayCutout).padding(horizontal = 10.u, vertical = 12.u),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        GlyphButton(Glyph.BACK, colour = OVER) { window.finish() }
        Titles(clip, player, Modifier.weight(1f).padding(horizontal = 6.u), OVER)
        if (window.shrinks) GlyphButton(Glyph.WINDOW, colour = OVER) {
            controls.shown = false // they would be seen for a moment in the small window
            window.shrink()
        }
        GlyphButton(Glyph.LOCK, colour = OVER) {
            controls.locked = true
            controls.touch()
        }
        GlyphButton(Glyph.MORE, colour = OVER) { controls.more = true }
    }
    Moves(player, controls, Modifier.align(Alignment.Center))
    Column(
        Modifier.align(Alignment.BottomCenter).fillMaxWidth().windowInsetsPadding(WindowInsets.displayCutout)
            .padding(horizontal = 20.u).padding(bottom = 18.u),
    ) {
        Resumed(player, OVER)
        Line(player, controls, OVER)
        Row(Modifier.fillMaxWidth().height(46.u), Arrangement.spacedBy(8.u), Alignment.CenterVertically) {
            Tools(player, window, controls, clip, OVER)
            GlyphButton(if (controls.full) Glyph.FIT else Glyph.FILL, colour = OVER) {
                controls.full = !controls.full
                controls.touch()
            }
            GlyphButton(Glyph.TURN, colour = OVER) {
                window.turn()
                controls.touch()
            }
        }
    }
}

@Composable
private fun Titles(clip: Clip, player: Player, modifier: Modifier, colour: Color, lines: Int = 1) = Column(modifier) {
    val place = player.list.indexOfFirst { it.uri == clip.uri }
    Label(clip.title, size = 17, color = colour, strong = true, lines = lines)
    val about = when {
        clip.preview -> "Vista previa · ${clip.site}"
        place >= 0 && player.list.size > 1 -> "${place + 1} de ${player.list.size}"
        else -> ""
    }
    if (about.isNotEmpty()) Label(about, size = 13.5f, color = colour.copy(alpha = .74f))
}

/** Before, back, play, forward and next. */
@Composable
private fun Moves(player: Player, controls: Controls, modifier: Modifier) = Row(modifier, Arrangement.spacedBy(14.u), Alignment.CenterVertically) {
    val several = player.list.size > 1
    val small = Modifier.size(56.u, 48.u)
    if (several) PlateGlyph(Glyph.PREVIOUS, small, size = 36) {
        player.step(-1)
        controls.touch()
    }
    PlateButton("−$JUMP", small, size = 17, enabled = player.duration > 0) {
        player.jump(-JUMP)
        controls.touch()
    }
    PlateGlyph(if (player.playing) Glyph.PAUSE else Glyph.PLAY, Modifier.size(86.u, 72.u), true, 58) {
        player.toggle()
        controls.touch()
    }
    PlateButton("+$JUMP", small, size = 17, enabled = player.duration > 0) {
        player.jump(JUMP)
        controls.touch()
    }
    if (several) PlateGlyph(Glyph.NEXT, small, size = 36, enabled = player.has(1)) {
        player.step(1)
        controls.touch()
    }
}

/** A long video goes on where it was left; this says so and starts it again. */
@Composable
private fun Resumed(player: Player, colour: Color) {
    if (player.resumed == 0) return
    Row(verticalAlignment = Alignment.CenterVertically) {
        Label("Sigue en ${clock(player.resumed)}", Modifier.weight(1f), 15, colour)
        PlateButton("Desde el inicio", Modifier.size(150.u, 38.u), size = 15) { player.restart() }
    }
}

/** Where it is, the bar and how long it lasts. */
@Composable
private fun Line(player: Player, controls: Controls, colour: Color) = Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
    val size = if (player.duration >= 3_600_000) 72 else 50
    Label(clock(player.position), Modifier.width(size.u), 15, colour)
    Track(player, controls, Modifier.weight(1f))
    Label(if (player.duration > 0) clock(player.duration) else "", Modifier.width(size.u), 15, colour, align = TextAlign.End)
}

/** The bar of the edition with its mark on top, which is moved with a finger. */
@Composable
private fun Track(player: Player, controls: Controls, modifier: Modifier) {
    val edition = LocalEdition.current
    val part = if (player.duration > 0) (player.position.toFloat() / player.duration).coerceIn(0f, 1f) else 0f
    BoxWithConstraints(
        modifier.height(44.u).semantics {
            contentDescription = "Momento"
            progressBarRangeInfo = ProgressBarRangeInfo(part, 0f..1f)
            setProgress { player.seek((it * player.duration).toInt()); true }
        }.pointerInput(player) {
            awaitEachGesture {
                val down = awaitFirstDown()
                if (player.duration == 0) return@awaitEachGesture
                down.consume()
                fun go(x: Float) {
                    val to = (x / size.width).coerceIn(0f, 1f) * player.duration
                    player.drag(to.toInt())
                    controls.hint = Hint(null, clock(to.toInt()))
                }
                controls.busy = true
                try {
                    go(down.position.x)
                    follow(down.id) { go(it.x) }
                } finally {
                    player.drop()
                    controls.busy = false
                    controls.touch()
                }
            }
        },
        Alignment.CenterStart,
    ) {
        Meter(part)
        if (!edition.console) Art("mark_${edition.key}_on.webp", Modifier.offset((maxWidth - 26.u) * part).size(26.u))
    }
}

/** Bar of the edition, as wide as the place it has: the one of the console is made of letters. */
@Composable
private fun Meter(level: Float, modifier: Modifier = Modifier) = BoxWithConstraints(modifier) {
    Progress(level * 100, Modifier.fillMaxWidth(), (maxWidth / (14 * .602f).u).toInt() - 2)
}

/** Speed and repeat, or the download of what is only a preview. */
@Composable
private fun RowScope.Tools(player: Player, window: PlayerActivity, controls: Controls, clip: Clip, colour: Color) {
    if (clip.preview && window.allowDownload && Finder.analysis?.url == clip.link && !Finder.sent && Finder.chosen.isNotEmpty()) {
        PlateButton("Descargar", Modifier.size(132.u, 42.u), true) {
            Finder.download(window)
            window.finish()
        }
    }
    PlateButton(speed(player.speed), Modifier.size(72.u, 38.u), size = 15) { controls.more = true }
    if (clip.kind != "loop") {
        val glyph = if (player.repeat == Repeat.ONE) Glyph.REPEAT_ONE else Glyph.REPEAT
        GlyphButton(glyph, colour = if (player.repeat == Repeat.NONE) colour.copy(alpha = .5f) else colour) {
            val ways = ways(player)
            player.repeat(ways[(ways.indexOf(player.repeat) + 1) % ways.size])
            controls.hint = Hint(null, "Repetir: ${name(player.repeat)}")
            controls.touch()
        }
    }
    Spacer(Modifier.weight(1f))
}

private fun ways(player: Player) = if (player.list.size > 1) Repeat.entries else listOf(Repeat.NONE, Repeat.ONE)

private fun name(how: Repeat) = when (how) { Repeat.NONE -> "no"; Repeat.ONE -> "este"; Repeat.ALL -> "todos" }

private fun speed(value: Float) = "${if (value % 1 == 0f) value.toInt() else value}x"

@Composable
private fun BoxScope.Locked(controls: Controls) {
    val left = controls.shown
    AnimatedVisibility(left, Modifier.align(Alignment.CenterStart), fadeIn(tween(120)), fadeOut(tween(200))) {
        PlateButton("Desbloquear", Modifier.padding(start = 40.u).size(132.u, 50.u), true) {
            controls.locked = false
            controls.touch()
        }
    }
    LaunchedEffect(controls.touches) {
        delay(2500)
        controls.shown = false
    }
}

/** What a gesture is changing. */
@Composable
private fun BoxScope.Shown(hint: Hint) {
    val edition = LocalEdition.current
    val centred = hint.place == Alignment.TopCenter
    Row(
        Modifier.align(hint.place).then(if (centred) Modifier.windowInsetsPadding(WindowInsets.displayCutout).padding(top = 74.u) else Modifier.padding(horizontal = 56.u))
            .height(48.u).plate(edition.sheet, edition.line).padding(horizontal = 16.u),
        Arrangement.spacedBy(10.u), Alignment.CenterVertically,
    ) {
        hint.glyph?.let { GlyphMark(it, edition.link, Modifier.size(32.u)) }
        if (hint.level >= 0) Meter(hint.level, Modifier.width(150.u))
        Label(hint.text, size = 18, strong = true)
    }
}

/** It is opening or waiting for the site. The files of the phone are faster than this notice. */
@Composable
private fun Opening() {
    var late by remember { mutableStateOf(false) }
    LaunchedEffect(Unit) {
        delay(350)
        late = true
    }
    if (late) Progress(-1f, Modifier.offset(y = 66.u).width(230.u)) // under the main button
}

@Composable
private fun Broken(player: Player, window: PlayerActivity, clip: Clip) {
    val edition = LocalEdition.current
    Column(Modifier.padding(horizontal = 36.u), horizontalAlignment = Alignment.CenterHorizontally) {
        Mascot(Modifier.width(260.u), .8f)
        Spacer(Modifier.height(10.u))
        Label(player.problem, color = edition.error, align = TextAlign.Center, lines = 4)
        Spacer(Modifier.height(18.u))
        Row(Modifier.height(46.u), Arrangement.spacedBy(10.u)) {
            PlateButton("Cerrar", Modifier.width(110.u).fillMaxHeight()) { window.finish() }
            Outside(window, clip, Modifier.width(190.u).fillMaxHeight(), true)
        }
    }
}

/** The file in another app, or the page of a link. */
@Composable
private fun Outside(window: PlayerActivity, clip: Clip, modifier: Modifier, main: Boolean = false, before: () -> Unit = {}) =
    PlateButton(if (clip.preview) "Abrir el link" else "Abrir con otra app", modifier, main, 15) {
        before()
        if (clip.preview) runCatching { window.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(clip.link))) }
        else if (!Gallery.open(window, clip.uri, clip.mime)) window.toast("No hay otra app para abrirlo.")
    }

// --- More options ---

@Composable
private fun More(player: Player, window: PlayerActivity, controls: Controls, loudness: Loudness, clip: Clip) = Box(
    Modifier.fillMaxSize().background(Color.Black.copy(alpha = .45f)).clickable(remember { MutableInteractionSource() }, null) { controls.more = false },
) {
    val edition = LocalEdition.current
    val lying = LocalConfiguration.current.orientation == Configuration.ORIENTATION_LANDSCAPE
    Column(
        (if (lying) Modifier.align(Alignment.CenterEnd).fillMaxHeight().width(440.u) else Modifier.align(Alignment.BottomCenter).fillMaxWidth())
            .background(edition.sheet).clickable(remember { MutableInteractionSource() }, null) {}
            .verticalScroll(rememberScrollState()).padding(horizontal = MARGIN.u).padding(top = 14.u, bottom = 26.u),
        Arrangement.spacedBy(8.u),
    ) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Label("Más opciones", Modifier.weight(1f), 22, strong = true, head = true)
            GlyphButton(Glyph.CLOSE) { controls.more = false }
        }
        Section("Velocidad")
        Row(Modifier.fillMaxWidth().height(40.u), Arrangement.spacedBy(6.u)) {
            SPEEDS.forEach { Chip(speed(it), it == player.speed, Modifier.weight(1f).fillMaxHeight()) { player.pace(it) } }
        }
        if (clip.kind != "loop") {
            Section("Repetir", Modifier.padding(top = 6.u))
            Row(Modifier.fillMaxWidth().height(40.u), Arrangement.spacedBy(8.u)) {
                ways(player).forEach { way ->
                    Chip(name(way).replaceFirstChar(Char::uppercase), way == player.repeat, Modifier.weight(1f).fillMaxHeight()) { player.repeat(way) }
                }
            }
        }
        Section("Volumen y brillo", Modifier.padding(top = 6.u))
        Level(Glyph.SOUND, loudness.level) { loudness.level = it }
        Level(Glyph.SUN, window.brightness) { window.brightness = it }
        Row(Modifier.fillMaxWidth().padding(top = 8.u).height(46.u), Arrangement.spacedBy(10.u)) {
            Outside(window, clip, Modifier.weight(1f).fillMaxHeight()) { player.pause() }
            if (!clip.preview) PlateButton("Compartir", Modifier.weight(1f).fillMaxHeight(), size = 15) {
                player.pause()
                window.startActivity(Gallery.shareIntent(listOf(clip.uri), clip.mime))
            }
        }
    }
}

/** The same as the gestures, for who cannot do them. */
@Composable
private fun Level(glyph: Glyph, start: Float, set: (Float) -> Unit) {
    var level by remember { mutableStateOf(start) }
    fun move(by: Float) {
        level = (level + by).coerceIn(0f, 1f)
        set(level)
    }
    Row(Modifier.fillMaxWidth().height(46.u), Arrangement.spacedBy(10.u), Alignment.CenterVertically) {
        GlyphMark(glyph, LocalEdition.current.link, Modifier.size(34.u))
        PlateButton("−", Modifier.size(52.u, 40.u), size = 20) { move(-.1f) }
        Meter(level, Modifier.weight(1f))
        PlateButton("+", Modifier.size(52.u, 40.u), size = 20) { move(.1f) }
    }
}

// --- Sounds ---

/** What is only heard is seen as the main screen: the art of the edition above and the controls in its panel. */
@Composable
private fun Listening(player: Player, window: PlayerActivity, controls: Controls, loudness: Loudness, clip: Clip) =
    BoxWithConstraints(Modifier.fillMaxSize()) {
        val edition = LocalEdition.current
        val top = (maxHeight - 560.u).coerceIn(60.u, 392.u) // lower, the art would show its end
        if (edition.console) Sprite("glitch_lain.webp", 24, Modifier.align(Alignment.TopCenter).padding(top = 60.u).size(278.u, 300.u), 240, true, 6)
        else Art("hero_${edition.key}.webp", Modifier.fillMaxWidth().height(460.u))
        Panel(top)
        Foot()
        Spacer(Modifier.fillMaxWidth().height(100.u).background(Brush.verticalGradient(listOf(Color.Black.copy(alpha = .55f), Color.Transparent))))
        Spacer(Modifier.fillMaxSize().gestures(player, window, controls, loudness))
        Row(Modifier.fillMaxWidth().windowInsetsPadding(WindowInsets.displayCutout).padding(horizontal = 10.u, vertical = 12.u)) {
            GlyphButton(Glyph.BACK, colour = OVER) { window.finish() }
            Spacer(Modifier.weight(1f))
            GlyphButton(Glyph.MORE, colour = OVER) { controls.more = true }
        }
        Column(
            Modifier.fillMaxSize().padding(top = top + 34.u).padding(horizontal = MARGIN.u).padding(bottom = 30.u),
            Arrangement.SpaceBetween, Alignment.CenterHorizontally,
        ) {
            Titles(clip, player, Modifier.fillMaxWidth(), edition.text, 2)
            Cover(clip, window, Modifier.weight(1f, false).height(210.u))
            Column {
                Resumed(player, edition.text)
                Line(player, controls, edition.text)
                Spacer(Modifier.height(10.u))
                Moves(player, controls, Modifier.align(Alignment.CenterHorizontally))
                Spacer(Modifier.height(14.u))
                Row(Modifier.fillMaxWidth().height(46.u), Arrangement.spacedBy(8.u), Alignment.CenterVertically) {
                    Tools(player, window, controls, clip, edition.text)
                }
            }
        }
    }

/** The cover of a song or, if it has none, the character of the edition. */
@Composable
private fun Cover(clip: Clip, window: PlayerActivity, modifier: Modifier) {
    val context = LocalContext.current
    val (ready, picture) = produceState<Pair<Boolean, ImageBitmap?>>(false to null, clip.uri) {
        value = false to null
        value = true to withContext(Dispatchers.IO) {
            when {
                !clip.preview -> Gallery.picture(context, clip.uri, 512, 512)
                window.allowDownload -> Finder.analysis?.takeIf { it.url == clip.link }?.let(Finder::cover)
                else -> window.previewAnalysis?.let(Engine::cover)
            }
        }
    }.value
    Box(modifier.fillMaxWidth(), Alignment.Center) {
        if (picture != null) Image(picture, null, Modifier.fillMaxHeight())
        else if (ready && !LocalEdition.current.console) Mascot(Modifier.fillMaxWidth())
    }
}
