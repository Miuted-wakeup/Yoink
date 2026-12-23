package com.descargador

import android.content.Intent
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.view.WindowManager
import androidx.activity.ComponentActivity
import androidx.activity.SystemBarStyle
import androidx.activity.compose.BackHandler
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.FastOutSlowInEasing
import androidx.compose.animation.core.tween
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.asPaddingValues
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.navigationBars
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.text.style.TextAlign
import androidx.core.content.IntentCompat
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

/** Small panel over the app that shared a link: it downloads without leaving that app. */
class ShareActivity : ComponentActivity() {
    private var job by mutableStateOf<Job?>(null)
    private var asking by mutableStateOf(false)
    private var problem by mutableStateOf("")

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val clear = android.graphics.Color.TRANSPARENT
        enableEdgeToEdge(SystemBarStyle.dark(clear), SystemBarStyle.dark(clear))
        if (Build.VERSION.SDK_INT >= 31) {
            window.addFlags(WindowManager.LayoutParams.FLAG_BLUR_BEHIND)
            window.attributes = window.attributes.apply { blurBehindRadius = 24 }
        }
        if (savedInstanceState != null) return finish() // the service goes on by itself
        receive(intent)
        setContent { EditionTheme(edition(Settings.edition)) { Sheet() } }
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        receive(intent)
    }

    private fun receive(intent: Intent) {
        val text = listOfNotNull(intent.getStringExtra(Intent.EXTRA_TEXT), intent.getStringExtra(Intent.EXTRA_SUBJECT)).joinToString(" ")
        val link = findLinks(text).firstOrNull()
        val file = IntentCompat.getParcelableExtra(intent, Intent.EXTRA_STREAM, Uri::class.java)
        val preset = intent.getStringExtra(Intent.EXTRA_SHORTCUT_ID) ?: if (Settings.askOnShare) "ask" else "best"
        job = null
        problem = ""
        asking = false
        when {
            link != null && preset == "ask" -> {
                asking = true
                Finder.search(link)
            }
            link != null -> job = Downloads.add(this, Job(link, preset))
            file != null -> job = Downloads.add(this, Job("", "file", shared = file))
            else -> problem = "Lo que compartiste no tiene ningún link. Usa «Compartir» en la publicación o copia su enlace."
        }
    }

    /** Replace the current download with another option of the same link. */
    private fun change(choice: Choice, from: Analysis) {
        job?.let(Downloads::cancel)
        job = Downloads.add(this, Job(from.url, choice.id, from))
        asking = false
    }

    // --- Screen ---

    @Composable
    private fun Sheet() {
        val edition = LocalEdition.current
        val shown = remember { Animatable(0f) }
        val scope = rememberCoroutineScope()
        val leave: () -> Unit = {
            scope.launch {
                shown.animateTo(0f, tween(180))
                finish()
            }
        }
        LaunchedEffect(Unit) { shown.animateTo(1f, tween(320, easing = FastOutSlowInEasing)) }
        LaunchedEffect(job?.phase) {
            if (job?.phase == Phase.DONE) {
                delay(3500)
                leave()
            }
        }
        BackHandler { leave() }
        BoxWithConstraints(
            Modifier.fillMaxSize().background(Color.Black.copy(alpha = .5f * shown.value))
                .clickable(remember { MutableInteractionSource() }, null, onClick = leave),
        ) {
            val bottom = WindowInsets.navigationBars.asPaddingValues().calculateBottomPadding()
            val top = maxHeight - 480.u - bottom
            Box(Modifier.fillMaxSize().graphicsLayer { translationY = (1 - shown.value) * size.height * .6f }) {
                Panel(top)
                if (!edition.console) Foot()
                Column(
                    Modifier.fillMaxSize().padding(top = top)
                        .clickable(remember { MutableInteractionSource() }, null) {}
                        .padding(horizontal = MARGIN.u).padding(bottom = bottom + 20.u),
                ) {
                    Spacer(Modifier.height((if (edition.console) 24 else 48).u))
                    val current = job
                    when {
                        asking -> Options(leave)
                        problem.isNotEmpty() -> Problem(problem, leave)
                        current != null -> Progress(current, leave)
                    }
                }
            }
        }
    }

    @Composable
    private fun Summary(title: String, line: String, state: String, colour: Color) {
        val edition = LocalEdition.current
        val scale = when (edition.key) { "rebecca" -> .54f; "maka" -> .58f; "riyo", "schooldays" -> .65f; else -> .74f }
        Row(Modifier.fillMaxWidth().height(146.u), verticalAlignment = Alignment.CenterVertically) {
            Box(Modifier.width(158.u), Alignment.Center) { Mascot(Modifier.fillMaxWidth(), scale) }
            Spacer(Modifier.width(12.u))
            Column {
                Label(title, size = 18, strong = true, lines = 2)
                if (line.isNotEmpty()) Label(line, Modifier.padding(top = 4.u), 14.5f, edition.muted)
                Label(state, Modifier.padding(top = 6.u), 15, colour, strong = true, lines = 4)
            }
        }
    }

    @Composable
    private fun ColumnScope.Progress(job: Job, leave: () -> Unit) {
        val edition = LocalEdition.current
        val found = job.analysis
        val choice = job.choice
        val colour = when (job.phase) { Phase.FAILED -> edition.error; Phase.DONE -> edition.success; else -> edition.link }
        val doing = if (job.phase == Phase.DOWNLOADING && choice != null) "Descargando ${choice.label}" else job.status
        Summary(job.title, listOfNotNull(found?.site, choice?.detail?.substringAfterLast(" · ")?.takeIf { ':' in it }).joinToString(" · "), doing, colour)
        Spacer(Modifier.height(16.u))
        Row(Modifier.height(30.u), verticalAlignment = Alignment.CenterVertically) {
            val percent = if (job.phase == Phase.DONE) 100f else job.percent
            Progress(if (job.phase == Phase.FAILED) 0f else percent, Modifier.weight(1f))
            Label(if (percent >= 0) "${percent.toInt()} %" else "···", Modifier.width(66.u), 18, edition.link, strong = true, align = TextAlign.End)
        }
        Label(if (job.phase == Phase.DOWNLOADING) job.detail else "", size = 13.5f, color = edition.muted)
        Spacer(Modifier.weight(1f))
        if (found != null && job.phase != Phase.FAILED) {
            Section("O prefiero")
            Spacer(Modifier.height(8.u))
            Row(Modifier.fillMaxWidth().height(46.u), Arrangement.spacedBy(10.u)) {
                for ((label, preset) in listOf("720p" to "720", "MP3" to "mp3", "GIF" to "gif")) {
                    val option = found.pick(preset, 0)
                    PlateButton(label, Modifier.weight(1f).fillMaxHeight(), enabled = option != null && option.id != choice?.id) {
                        if (option != null) change(option, found)
                    }
                }
                PlateButton("Más…", Modifier.weight(1f).fillMaxHeight()) { asking = true }
            }
        }
        Spacer(Modifier.weight(1f))
        Buttons {
            when (job.phase) {
                Phase.DONE -> {
                    PlateButton("Cerrar", Modifier.weight(1f).fillMaxHeight(), onClick = leave)
                    PlateButton("Ver", Modifier.weight(1f).fillMaxHeight(), true, 17) {
                        job.files.firstOrNull()?.let { Gallery.open(this@ShareActivity, it.uri, it.mime) }
                        finish()
                    }
                }
                Phase.FAILED -> {
                    val retry: () -> Unit = {
                        this@ShareActivity.job = Downloads.add(this@ShareActivity, Job(job.url, job.preset, job.analysis, job.shared))
                    }
                    if (job.needsLogin) {
                        PlateButton("Reintentar", Modifier.weight(1f).fillMaxHeight(), onClick = retry)
                        PlateButton("Abrir ajustes", Modifier.weight(1f).fillMaxHeight(), true, 17) {
                            Overlays.current = Overlay.SETTINGS
                            startActivity(Intent(this@ShareActivity, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
                            finish()
                        }
                    } else {
                        PlateButton("Cerrar", Modifier.weight(1f).fillMaxHeight(), onClick = leave)
                        PlateButton("Reintentar", Modifier.weight(1f).fillMaxHeight(), true, 17, onClick = retry)
                    }
                }
                else -> {
                    PlateButton("Cancelar", Modifier.weight(1f).fillMaxHeight()) {
                        Downloads.cancel(job)
                        leave()
                    }
                    PlateButton("Ocultar", Modifier.weight(1f).fillMaxHeight(), true, 17, onClick = leave)
                }
            }
        }
        if (job.phase.active) Label(
            "Si la ocultas, sigue en las notificaciones", Modifier.fillMaxWidth().padding(top = 8.u), 13.5f, edition.muted, align = TextAlign.Center,
        )
    }

    @Composable
    private fun ColumnScope.Options(leave: () -> Unit) {
        val edition = LocalEdition.current
        val found = job?.analysis ?: Finder.analysis
        if (found == null) {
            if (Finder.busy) {
                Summary(Finder.link, "", "Buscando opciones…", edition.link)
                Spacer(Modifier.height(16.u))
                Progress(-1f)
                Spacer(Modifier.weight(1f))
                Buttons { PlateButton("Cancelar", Modifier.weight(1f).fillMaxHeight()) { Finder.stop(); leave() } }
            } else Problem(Finder.message, leave)
            return
        }
        val chosen = remember(found.id) { mutableStateListOf(job?.choice?.id ?: found.pick("best", Settings.shareLimit)!!.id) }
        Label(found.title, size = 18, strong = true)
        Spacer(Modifier.height(4.u))
        Section("Opciones de descarga")
        LazyColumn(Modifier.weight(1f)) {
            items(found.choices, key = { it.id }) { choice ->
                OptionRow(choice.label, if (choice.side > 0) choice.detail.substringAfter("~", "").substringBefore(" · ") else choice.detail, choice.id in chosen) {
                    if (!chosen.remove(choice.id)) chosen.add(choice.id)
                }
            }
        }
        Spacer(Modifier.height(10.u))
        Buttons {
            PlateButton("Cancelar", Modifier.weight(1f).fillMaxHeight()) {
                job?.let(Downloads::cancel)
                leave()
            }
            PlateButton("Descargar", Modifier.weight(1f).fillMaxHeight(), true, 17, chosen.isNotEmpty()) {
                val current = job
                val picked = found.choices.filter { it.id in chosen }
                // What is already being downloaded is not started again.
                val rest = picked.filter { it.id != current?.choice?.id || current.phase == Phase.CANCELLED }
                if (current != null && current.choice !in picked) Downloads.cancel(current)
                rest.forEach { job = Downloads.add(this@ShareActivity, Job(found.url, it.id, found)) }
                asking = false
            }
        }
    }

    @Composable
    private fun ColumnScope.Problem(text: String, leave: () -> Unit) {
        Summary("No se pudo descargar", "", text, LocalEdition.current.error)
        Spacer(Modifier.weight(1f))
        Buttons { PlateButton("Cerrar", Modifier.weight(1f).fillMaxHeight(), true, 17, onClick = leave) }
    }

    @Composable
    private fun Buttons(content: @Composable androidx.compose.foundation.layout.RowScope.() -> Unit) =
        Row(Modifier.fillMaxWidth().height(52.u), Arrangement.spacedBy(12.u), content = content)
}
