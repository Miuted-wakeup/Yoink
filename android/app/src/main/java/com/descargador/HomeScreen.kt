package com.descargador

import android.content.Context
import android.net.Uri
import android.text.format.DateUtils
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.asPaddingValues
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.navigationBars
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.produceState
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.platform.LocalFocusManager
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.coerceIn
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import kotlin.random.Random

const val MARGIN = 24

@Composable
fun HomeScreen(onSelect: (Edition) -> Unit) {
    val edition = LocalEdition.current
    BoxWithConstraints(Modifier.fillMaxSize().background(edition.sheet)) {
        // The panel needs about 675 units; the artwork gets the rest.
        val top = (maxHeight - 675.u).coerceIn(210.u, 392.u)
        Art("hero_${edition.key}.webp", Modifier.fillMaxWidth().height(460.u))
        Particles(Modifier.fillMaxWidth().height(top))
        Box(Modifier.fillMaxWidth().height(80.u).background(Brush.verticalGradient(listOf(Color(0x80000000), Color.Transparent))))
        Panel(top)
        Foot()
        Column(Modifier.fillMaxSize().padding(top = top)) {
            Header(onSelect)
            Column(Modifier.padding(horizontal = MARGIN.u)) {
                Spacer(Modifier.height(16.u))
                LinkField()
                Spacer(Modifier.height(14.u))
                Results(Modifier.weight(1f))
                Spacer(Modifier.height(10.u))
                Actions()
                Spacer(Modifier.height(WindowInsets.navigationBars.asPaddingValues().calculateBottomPadding() + 14.u))
            }
        }
    }
}

@Composable
private fun Header(onSelect: (Edition) -> Unit) {
    val edition = LocalEdition.current
    Box(Modifier.fillMaxWidth().height(102.u)) {
        Art("title_${edition.key}.webp", Modifier.offset(9.u, 22.u).size(340.u, 60.u))
        Label(edition.name, Modifier.offset(MARGIN.u, 72.u), 15, edition.link, head = true)
        Row(Modifier.align(Alignment.TopEnd).offset(y = 26.u).padding(end = 12.u)) {
            GlyphButton(Glyph.FOLDER) { Overlays.current = Overlay.DOWNLOADS }
            GlyphButton(Glyph.GEAR) { Overlays.current = Overlay.SETTINGS }
        }
    }
    EditionButtons(Modifier.padding(horizontal = MARGIN.u), onSelect = onSelect)
}

/** Looks for a link; several go straight to the queue, each with its recommended option. */
private fun search(context: Context, text: String) {
    val links = findLinks(text)
    if (links.size > 1) {
        links.forEach { Downloads.add(context, Job(it, "best")) }
        context.toast("${links.size} links en cola.")
        Finder.clear()
    } else Finder.search(text)
    Notices.last = null
}

@Composable
private fun LinkField() {
    val edition = LocalEdition.current
    val context = LocalContext.current
    val focus = LocalFocusManager.current
    Row(Modifier.fillMaxWidth().height(50.u).plate(edition.field, edition.line), verticalAlignment = Alignment.CenterVertically) {
        Box(Modifier.weight(1f).padding(start = 14.u), Alignment.CenterStart) {
            if (Finder.link.isEmpty()) Label("Pega o escribe un link", color = edition.muted)
            BasicTextField(
                Finder.link, { Finder.link = it }, Modifier.fillMaxWidth(), singleLine = true,
                textStyle = textStyle(16.5f, edition.text), cursorBrush = SolidColor(edition.link),
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Uri, imeAction = ImeAction.Go, autoCorrectEnabled = false),
                keyboardActions = KeyboardActions(onGo = {
                    focus.clearFocus()
                    search(context, Finder.link)
                }),
            )
        }
        if (Finder.link.isEmpty()) Spacer(Modifier.width(14.u)) else GlyphButton(Glyph.CLEAR) {
            focus.clearFocus()
            Finder.clear()
            Notices.last = null
        }
    }
}

@Composable
private fun Results(modifier: Modifier) {
    val analysis = Finder.analysis
    when {
        analysis != null -> Options(analysis, modifier)
        !Finder.busy && Finder.message.isEmpty() && History.present.isNotEmpty() -> Recents(modifier)
        else -> Waiting(modifier)
    }
}

/** The character while there is nothing to show, a search is going on or it failed. */
@Composable
private fun Waiting(modifier: Modifier) {
    val edition = LocalEdition.current
    val context = LocalContext.current
    Column(modifier.fillMaxWidth(), Arrangement.Center, Alignment.CenterHorizontally) {
        // The reason and its buttons need the room.
        Mascot(Modifier.fillMaxWidth(), if (Finder.message.isEmpty()) 1f else .7f)
        when {
            Finder.busy -> {
                Label(if (!Engine.ready) "Preparando el motor…" else "Buscando opciones…", color = edition.muted)
                Spacer(Modifier.height(12.u))
                Progress(-1f, Modifier.width(260.u))
            }
            Finder.message.isNotEmpty() -> {
                Label(Finder.message, color = edition.error, align = TextAlign.Center, lines = 4)
                Row(Modifier.padding(top = 12.u).height(40.u), Arrangement.spacedBy(10.u)) {
                    PlateButton("Reintentar", Modifier.width(118.u).fillMaxHeight(), size = 15) { search(context, Finder.link) }
                    if (Finder.needsLogin) PlateButton("Abrir ajustes", Modifier.width(128.u).fillMaxHeight(), size = 15) {
                        Overlays.current = Overlay.SETTINGS
                    }
                }
            }
            else -> Label("Comparte un video con esta app\no pega un link", color = edition.muted, align = TextAlign.Center, lines = 2)
        }
    }
}

/** The last three downloads, at one touch. */
@Composable
private fun Recents(modifier: Modifier) {
    val edition = LocalEdition.current
    val context = LocalContext.current
    Column(modifier) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Section("Lo último que bajaste", Modifier.weight(1f))
            Label(
                "Ver todo",
                Modifier.clickable(role = Role.Button) { Overlays.current = Overlay.DOWNLOADS }.padding(start = 12.u, top = 6.u, bottom = 6.u),
                14, edition.link, strong = true,
            )
        }
        Spacer(Modifier.height(8.u))
        Row(Modifier.fillMaxWidth(), Arrangement.spacedBy(12.u)) {
            val last = History.present.take(3)
            last.forEach { entry ->
                val uri = Uri.parse(entry.uri)
                Column(Modifier.weight(1f).clickable(role = Role.Button) {
                    when {
                        !Gallery.exists(context, uri) -> {
                            context.toast("Ese archivo ya no está en el celular.")
                            History.remove(entry.uri)
                        }
                        !Gallery.show(context, uri, entry.mime, entry.title) -> {
                            context.toast("No hay una app para abrirlo.")
                        }
                    }
                }) {
                    Cover(entry.uri, entry.title.substringAfterLast('.', "").uppercase(), Modifier.fillMaxWidth().height(96.u)) {
                        Gallery.picture(context, uri, 360, 256)
                    }
                    Spacer(Modifier.height(5.u))
                    Label(entry.title.substringBeforeLast('.'), size = 14, strong = true)
                    Label(ago(entry.time), size = 12.5f, color = edition.muted)
                }
            }
            repeat(3 - last.size) { Spacer(Modifier.weight(1f)) }
        }
        // A download in progress, or the last one, needs the room of this.
        if (Downloads.active.isEmpty() && Notices.last == null) Row(
            Modifier.fillMaxWidth().weight(1f), Arrangement.Center, Alignment.CenterVertically,
        ) {
            Mascot(Modifier.width((if (edition.key == "maka") 190 else 150).u), .6f)
            Label("También puedes compartir\nun video desde cualquier app", size = 15, color = edition.muted, lines = 2)
        }
    }
}

private fun ago(time: Long) = DateUtils.getRelativeTimeSpanString(
    time, System.currentTimeMillis(), DateUtils.MINUTE_IN_MILLIS, DateUtils.FORMAT_ABBREV_RELATIVE,
).toString()

/** A picture that is loaded aside, once for each [key]; if there is none, [empty] or [name] over [placeholderColor]. */
@Composable
internal fun Cover(
    key: Any, name: String, modifier: Modifier,
    placeholderColor: Color = LocalEdition.current.field,
    initial: ImageBitmap? = null,
    empty: (@Composable () -> Unit)? = null,
    load: suspend () -> ImageBitmap?,
) {
    val edition = LocalEdition.current
    val (ready, picture) = produceState<Pair<Boolean, ImageBitmap?>>((initial != null) to initial, key) {
        if (initial != null) {
            value = true to initial
        } else {
            value = true to withContext(Dispatchers.IO) { load() }
        }
    }.value
    Box(modifier.background(placeholderColor), Alignment.Center) {
        if (picture != null) Image(picture, null, Modifier.fillMaxSize(), contentScale = ContentScale.Crop)
        else if (ready) {
            if (empty != null) empty() else Label(name, size = 17, color = edition.muted, head = true)
        }
    }
}

private val KINDS = listOf("video" to "Video", "audio" to "Audio", "gif" to "GIF", "image" to "Imagen")

/** What the link is, the types of file that it can be and the options of the chosen one. */
@Composable
private fun Options(analysis: Analysis, modifier: Modifier) {
    val edition = LocalEdition.current
    val context = LocalContext.current
    Column(modifier) {
        Row(Modifier.fillMaxWidth().height(84.u), verticalAlignment = Alignment.CenterVertically) {
            val name = KINDS.firstOrNull { it.first == analysis.recommended.kind }?.second.orEmpty().uppercase()
            PreviewCover(
                analysis = analysis,
                opening = Finder.opening,
                modifier = Modifier.width(150.u).fillMaxHeight(),
                fallbackLabel = name,
                load = { Finder.cover(analysis) },
            ) { Finder.preview(context) }
            Spacer(Modifier.width(14.u))
            Column {
                Label(analysis.title, strong = true, lines = 2)
                Spacer(Modifier.height(4.u))
                Label(analysis.site + if (analysis.files > 1) " · ${analysis.files} archivos" else "", size = 13.5f, color = edition.muted)
            }
        }
        val kinds = KINDS.filter { (kind, _) -> analysis.choices.any { it.kind == kind } }
        if (kinds.size > 1) Row(Modifier.fillMaxWidth().padding(top = 12.u).height(40.u), Arrangement.spacedBy(10.u)) {
            kinds.forEach { (kind, name) -> Chip(name, kind == Finder.kind, Modifier.weight(1f).fillMaxHeight(), 15) { Finder.show(kind) } }
        }
        Spacer(Modifier.height(8.u))
        LazyColumn(Modifier.weight(1f)) {
            items(analysis.choices.filter { it.kind == Finder.kind }, key = { it.id }) { choice ->
                OptionRow(choice.short, choice.about, choice.id in Finder.chosen) { Finder.toggle(choice) }
            }
        }
    }
}

/** How the downloads go and the main button, which says what comes next. */
@Composable
private fun Actions() {
    val context = LocalContext.current
    val edition = LocalEdition.current
    val focus = LocalFocusManager.current
    val active = Downloads.active
    val done = Notices.last?.takeIf { it in Downloads.jobs }
    Column {
        if (active.isNotEmpty()) {
            JobProgress(active.first(), active.size - 1)
            Spacer(Modifier.height(10.u))
        } else if (done != null) {
            Row(Modifier.fillMaxWidth().height(44.u), verticalAlignment = Alignment.CenterVertically) {
                val failed = done.phase == Phase.FAILED
                Label(done.status, Modifier.weight(1f), 15, if (failed) edition.error else edition.success, lines = 2)
                done.files.firstOrNull()?.let { file ->
                    PlateButton("Ver", Modifier.size(84.u, 40.u), size = 15) { Gallery.show(context, file.uri, file.mime, file.name) }
                }
            }
            Spacer(Modifier.height(10.u))
        }
        val button = Modifier.fillMaxWidth().height(62.u)
        val count = Finder.chosen.size
        when {
            Finder.busy -> PlateButton("Cancelar", button, size = 18) { Finder.stop() }
            Finder.typed -> PlateButton("Buscar", button, true, 20) {
                focus.clearFocus()
                search(context, Finder.link)
            }
            Finder.analysis != null && !Finder.sent -> PlateButton(if (count > 1) "Descargar ($count)" else "Descargar", button, true, 20, count > 0) {
                Notices.last = null
                Finder.download(context)
            }
            else -> PlateButton("Pegar link", button, true, 20) {
                copiedText(context)?.takeIf { it.isNotBlank() }?.let { search(context, it) } ?: context.toast("No hay nada copiado.")
            }
        }
    }
}

/** Last finished download, shown for a while in the main screen. */
object Notices {
    var last by mutableStateOf<Job?>(null)

    init {
        Downloads.onFinished { job -> if (job.phase != Phase.CANCELLED) last = job }
    }
}

@Composable
fun JobProgress(job: Job, others: Int = 0) {
    val edition = LocalEdition.current
    Row(verticalAlignment = Alignment.CenterVertically) {
        Progress(job.percent, Modifier.weight(1f))
        Label(if (job.percent >= 0) "${job.percent.toInt()} %" else "···", Modifier.width(66.u), 18, edition.link, strong = true, align = TextAlign.End)
    }
    Spacer(Modifier.height(6.u))
    Row(Modifier.height(40.u), verticalAlignment = Alignment.CenterVertically) {
        Label(job.status + if (others > 0) " · $others en cola" else "", Modifier.weight(1f), 14.5f, edition.muted)
        PlateButton("Cancelar", Modifier.size(104.u, 38.u), size = 15) { Downloads.cancel(job) }
    }
}

/** A few sparks or petals in front of the artwork. */
@Composable
private fun Particles(modifier: Modifier) {
    val edition = LocalEdition.current
    if (edition.particles.isEmpty()) return
    class Spark(val colour: Color, var x: Float, var y: Float, val depth: Float, val drift: Float)

    val unit = LocalUnit.current
    val random = remember(edition.key) { Random(5) }
    val sparks = remember(edition.key) {
        List(14) { Spark(edition.particles.random(random), random.nextFloat(), random.nextFloat(), .5f + random.nextFloat() / 2, random.nextFloat() * 18 - 9) }
    }
    val last = remember { longArrayOf(0) }
    Canvas(modifier.graphicsLayer {}) {
        val now = Clock.time
        val elapsed = if (last[0] == 0L) 0f else ((now - last[0]) / 1000f).coerceIn(0f, .1f)
        last[0] = now
        val u = unit.toPx()
        for (spark in sparks) {
            spark.y += (if (edition.falls) 46 else -34) * spark.depth * elapsed * u / size.height
            spark.x += spark.drift * elapsed * u / size.width
            if (spark.y !in -.05f..1.05f || spark.x !in 0f..1f) {
                spark.x = random.nextFloat()
                spark.y = if (edition.falls) -.03f else 1.03f
            }
            drawCircle(spark.colour, (1.4f + 2.2f * spark.depth) / 2 * u, Offset(spark.x * size.width, spark.y * size.height))
        }
    }
}
