package com.descargador

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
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
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableLongStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.runtime.withFrameNanos
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalFocusManager
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.coerceIn
import kotlinx.coroutines.delay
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

@Composable
private fun LinkField() {
    val edition = LocalEdition.current
    val context = LocalContext.current
    val focus = LocalFocusManager.current
    var searched by remember { mutableStateOf(Finder.link) }
    val search = { text: String ->
        focus.clearFocus()
        val links = findLinks(text)
        if (links.size > 1) {
            // Several links go straight to the queue, each with its recommended option.
            links.forEach { Downloads.add(context, Job(it, "best")) }
            context.toast("${links.size} links en cola.")
            Finder.clear()
        } else {
            Finder.search(text)
            searched = Finder.link
        }
    }
    val typed = Finder.link.isNotBlank() && Finder.link != searched
    Row(Modifier.fillMaxWidth().height(50.u)) {
        Box(Modifier.weight(1f).fillMaxHeight().plate(edition.field, edition.line).padding(horizontal = 14.u), Alignment.CenterStart) {
            if (Finder.link.isEmpty()) Label("Pega un link…", color = edition.muted)
            BasicTextField(
                Finder.link, { Finder.link = it }, Modifier.fillMaxWidth(), singleLine = true,
                textStyle = textStyle(16.5f, edition.text), cursorBrush = SolidColor(edition.link),
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Uri, imeAction = ImeAction.Go, autoCorrectEnabled = false),
                keyboardActions = KeyboardActions(onGo = { search(Finder.link) }),
            )
        }
        Spacer(Modifier.width(10.u))
        PlateButton(if (typed) "Buscar" else "Pegar", Modifier.width(96.u).fillMaxHeight()) {
            if (typed) search(Finder.link)
            else copiedText(context)?.takeIf { it.isNotBlank() }?.let(search) ?: context.toast("No hay nada copiado.")
        }
    }
}

@Composable
private fun Results(modifier: Modifier) {
    val edition = LocalEdition.current
    val analysis = Finder.analysis
    if (analysis == null) {
        Column(modifier.fillMaxWidth(), Arrangement.Center, Alignment.CenterHorizontally) {
            Mascot(Modifier.fillMaxWidth())
            when {
                Finder.busy -> {
                    Label(if (Engine.version.isEmpty()) "Preparando el motor…" else "Buscando opciones…", color = edition.muted)
                    Spacer(Modifier.height(12.u))
                    Progress(-1f, Modifier.width(260.u))
                }
                Finder.message.isNotEmpty() -> Label(Finder.message, color = edition.error, align = TextAlign.Center, lines = 4)
                else -> Label("Comparte un video con esta app\no pega un link", color = edition.muted, align = TextAlign.Center, lines = 2)
            }
        }
        return
    }
    Column(modifier) {
        Label(analysis.title, strong = true)
        Spacer(Modifier.height(4.u))
        Section("Opciones de descarga")
        Spacer(Modifier.height(4.u))
        LazyColumn(Modifier.weight(1f)) {
            items(analysis.choices, key = { it.id }) { choice ->
                OptionRow(
                    choice.label, listOf(if (choice.recommended) "Recomendada" else "", choice.detail.substringAfter("~").let {
                        // The resolution is already in the name; the size is what matters on the phone.
                        if (choice.side > 0) it.substringBefore(" · ") else it
                    }).filter(String::isNotEmpty).joinToString(" · "),
                    choice.id in Finder.chosen,
                ) { Finder.toggle(choice) }
            }
        }
    }
}

@Composable
private fun Actions() {
    val context = LocalContext.current
    val edition = LocalEdition.current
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
                    PlateButton("Ver", Modifier.size(84.u, 40.u), size = 15) { Gallery.open(context, file.uri, file.mime) }
                }
            }
            Spacer(Modifier.height(10.u))
        }
        val count = Finder.chosen.size
        if (Finder.analysis != null) {
            PlateButton(if (count > 1) "Descargar ($count)" else "Descargar", Modifier.fillMaxWidth().height(56.u), true, 19, count > 0) {
                Notices.last = null
                Finder.download(context)
            }
        } else PlateButton("Mis descargas", Modifier.fillMaxWidth().height(56.u), size = 17) { Overlays.current = Overlay.DOWNLOADS }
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
    if (!animated() || edition.particles.isEmpty()) return
    class Spark(val colour: Color, var x: Float, var y: Float, val depth: Float, val drift: Float)

    val unit = LocalUnit.current
    val random = remember(edition.key) { Random(5) }
    val sparks = remember(edition.key) {
        List(14) { Spark(edition.particles.random(random), random.nextFloat(), random.nextFloat(), .5f + random.nextFloat() / 2, random.nextFloat() * 18 - 9) }
    }
    var frame by remember { mutableLongStateOf(0L) }
    LaunchedEffect(edition.key) {
        while (true) {
            withFrameNanos { frame = it }
            delay(24) // about 30 images per second are enough
        }
    }
    val last = remember { longArrayOf(0) }
    Canvas(modifier) {
        val now = frame
        val elapsed = if (last[0] == 0L) 0f else ((now - last[0]) / 1e9f).coerceIn(0f, .1f)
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
