package com.descargador

import android.content.Intent
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.view.WindowManager
import androidx.activity.ComponentActivity
import androidx.activity.SystemBarStyle
import androidx.activity.compose.BackHandler
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.FastOutSlowInEasing
import androidx.compose.animation.core.animateDpAsState
import androidx.compose.animation.core.tween
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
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
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.navigationBars
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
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
import androidx.compose.ui.unit.dp
import androidx.core.content.IntentCompat
import androidx.lifecycle.Lifecycle
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlin.concurrent.thread

/**
 * Small panel over the app that shared a link: it asks for the format and downloads without
 * leaving that app. The widget opens it too, with the link that was copied.
 */
class ShareActivity : ComponentActivity() {
    private var job by mutableStateOf<Job?>(null)
    private var asking by mutableStateOf(false)
    private var problem by mutableStateOf("")
    private var pasting = false
    private val main = Handler(Looper.getMainLooper())
    private var previewOpening by mutableStateOf(false)
    private var pictureFor by mutableStateOf<Analysis?>(null)
    private var previewGen = 0

    private companion object {
        const val ASKING = "asking"
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val clear = android.graphics.Color.TRANSPARENT
        enableEdgeToEdge(SystemBarStyle.dark(clear), SystemBarStyle.dark(clear))
        if (Build.VERSION.SDK_INT >= 31) {
            window.addFlags(WindowManager.LayoutParams.FLAG_BLUR_BEHIND)
            window.attributes = window.attributes.apply { blurBehindRadius = 24 }
        }
        // The system made the panel again: a download goes on by itself, but a question still needs its answer.
        if (savedInstanceState?.getBoolean(ASKING) == false) return finish()
        if (savedInstanceState != null && Finder.link.isNotEmpty()) asking = true else receive(intent)
        setContent { EditionTheme(edition(Settings.edition)) { Sheet() } }
    }

    override fun onStart() {
        super.onStart()
        Clock.wake()
        Updates.lookSoon(this)
    }

    override fun onUserInteraction() = Clock.wake()

    override fun onSaveInstanceState(outState: Bundle) {
        super.onSaveInstanceState(outState)
        outState.putBoolean(ASKING, asking && job == null)
    }

    override fun onDestroy() {
        super.onDestroy()
        cancelPreview()
        if (isFinishing) Finder.clear() // nobody will choose any more among the options of this link
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        receive(intent)
    }

    /** The clipboard can only be read while the window has the focus. */
    override fun onWindowFocusChanged(hasFocus: Boolean) {
        super.onWindowFocusChanged(hasFocus)
        if (hasFocus && pasting) paste()
    }

    private fun paste() {
        pasting = false
        val link = copiedText(this)?.let(::findLinks)?.firstOrNull()
        if (link != null) ask(link)
        else problem = "No tienes ningún link copiado. Copia el enlace de la publicación y vuelve a tocar «Pegar link»."
    }

    private fun cancelPreview() {
        previewGen++
        previewOpening = false
        pictureFor = null
    }

    /** Shows what [found] has before downloading it: a picture over this panel, or the rest in the player. */
    private fun preview(found: Analysis) {
        if (found.preview.isEmpty()) return
        if (found.preview == "image" || found.preview == "gif") {
            previewGen++
            previewOpening = false
            pictureFor = found
            return
        }
        if (previewOpening) return
        val gen = ++previewGen
        previewOpening = true
        thread(name = "preview") {
            val clip = runCatching { Engine.preview(found) }
            main.post {
                if (gen != previewGen) return@post
                previewOpening = false
                val currentFound = job?.analysis ?: Finder.analysis
                if (isFinishing || isDestroyed || !asking || currentFound?.id != found.id ||
                    !lifecycle.currentState.isAtLeast(Lifecycle.State.STARTED)
                ) return@post
                clip.onSuccess { PlayerActivity.show(this, it, allowDownload = false, analysis = found) }
                    .onFailure { toast("No se pudo abrir la vista previa.") }
            }
        }
    }

    private fun ask(link: String) {
        cancelPreview()
        asking = true
        Finder.search(link)
    }

    private fun receive(intent: Intent) {
        cancelPreview()
        val text = listOfNotNull(intent.getStringExtra(Intent.EXTRA_TEXT), intent.getStringExtra(Intent.EXTRA_SUBJECT)).joinToString(" ")
        val link = findLinks(text).firstOrNull()
        val file = IntentCompat.getParcelableExtra(intent, Intent.EXTRA_STREAM, Uri::class.java)
        val preset = intent.getStringExtra(Intent.EXTRA_SHORTCUT_ID) ?: if (Settings.askOnShare) "ask" else "best"
        job = null
        problem = ""
        asking = false
        pasting = intent.action == MainActivity.ACTION_PASTE
        when {
            pasting -> if (hasWindowFocus()) paste()
            link != null && preset == "ask" -> ask(link)
            link != null -> job = Downloads.add(this, Job(link, preset))
            file != null -> job = Downloads.add(this, Job("", "file", shared = file))
            else -> problem = "Lo que compartiste no tiene ningún link. Usa «Compartir» en la publicación o copia su enlace."
        }
    }

    /** Replace the current download with another option of the same link. */
    private fun change(choice: Choice, from: Analysis) {
        cancelPreview()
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
            cancelPreview()
            if (asking && job == null) Finder.stop() // nobody waits for the answer any more
            scope.launch {
                shown.animateTo(0f, tween(180))
                finish()
            }
        }
        LaunchedEffect(Unit) { shown.animateTo(1f, tween(320, easing = FastOutSlowInEasing)) }
        LaunchedEffect(job?.phase, asking) {
            if (job?.phase == Phase.DONE && !asking) {
                delay(3500)
                leave()
            }
        }
        BackHandler { if (pictureFor != null) pictureFor = null else leave() }
        BoxWithConstraints(
            Modifier.fillMaxSize().background(Color.Black.copy(alpha = .5f * shown.value))
                .clickable(remember { MutableInteractionSource() }, null, onClick = { if (pictureFor == null) leave() }),
        ) {
            val bottom = WindowInsets.navigationBars.asPaddingValues().calculateBottomPadding()
            // The question needs room for the list of qualities.
            val room by animateDpAsState(if (asking && (job?.analysis ?: Finder.analysis) != null) 650.u else 480.u, tween(260), label = "room")
            val top = (maxHeight - room - bottom).coerceAtLeast(0.dp)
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
            var lastPicture by remember { mutableStateOf<Analysis?>(null) }
            if (pictureFor != null) lastPicture = pictureFor
            AnimatedVisibility(
                pictureFor != null,
                enter = fadeIn(tween(160)),
                exit = fadeOut(tween(160)),
            ) {
                val target = pictureFor ?: lastPicture
                DisposableEffect(Unit) {
                    onDispose { if (pictureFor == null) lastPicture = null }
                }
                PicturePanel(found = target, allowDownload = false) { pictureFor = null }
            }
        }
    }

    private fun mascotScale(edition: Edition) =
        when (edition.key) { "rebecca" -> .54f; "maka" -> .58f; "riyo", "schooldays" -> .65f; else -> .74f }

    @Composable
    private fun Summary(
        title: String, line: String, state: String, colour: Color, size: Float = 1f,
        leading: (@Composable () -> Unit)? = null,
    ) {
        val edition = LocalEdition.current
        Row(Modifier.fillMaxWidth().heightIn(min = (146 * size).u), verticalAlignment = Alignment.CenterVertically) {
            if (leading != null) leading()
            else Box(Modifier.width((158 * size).u), Alignment.Center) { Mascot(Modifier.fillMaxWidth(), mascotScale(edition) * size) }
            Spacer(Modifier.width(12.u))
            Column(Modifier.weight(1f)) {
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
        Summary(job.title, found?.line.orEmpty(), doing, colour)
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
        if (job.phase == Phase.FAILED) Remedies(job.needsLogin, leave) { this@ShareActivity.job = Downloads.repeat(this@ShareActivity, job) }
        else Buttons {
            when (job.phase) {
                Phase.DONE -> {
                    PlateButton("Cerrar", Modifier.weight(1f).fillMaxHeight(), onClick = leave)
                    PlateButton("Ver", Modifier.weight(1f).fillMaxHeight(), true, 17) {
                        job.files.firstOrNull()?.let { Gallery.show(this@ShareActivity, it.uri, it.mime, it.name) }
                        finish()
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

    private val Analysis.line get() = listOf(site, duration).filter(String::isNotEmpty).joinToString(" · ")

    /** Format and quality of the link, before or instead of the current download. */
    @Composable
    private fun ColumnScope.Options(leave: () -> Unit) {
        val edition = LocalEdition.current
        val current = job
        val found = current?.analysis ?: Finder.analysis
        if (found == null) {
            if (Finder.busy) {
                Summary(Finder.link.substringAfter("://").removePrefix("www."), "", Finder.notice.ifEmpty { "Buscando formatos y calidades…" }, edition.link)
                Spacer(Modifier.height(16.u))
                Progress(-1f)
                Spacer(Modifier.weight(1f))
                Buttons { PlateButton("Cancelar", Modifier.weight(1f).fillMaxHeight(), onClick = leave) }
            } else Problem(Finder.message, leave, Finder.needsLogin) { Finder.search(Finder.link) }
            return
        }
        fun isCurrent(option: Option) = current != null && option.choice.id == current.choice?.id &&
            (option.audio == null || option.audio == (current.audio ?: Settings.audioQuality))

        val formats = remember(found.id) { formats(found) }
        var format by remember(found.id) {
            mutableStateOf(
                formats.firstOrNull { it.options.any(::isCurrent) }
                    ?: Settings.formats.firstNotNullOfOrNull { name -> formats.firstOrNull { it.name == name } } ?: formats.first()
            )
        }
        val chosen = remember(found.id) { mutableStateListOf(format.options.firstOrNull(::isCurrent) ?: format.usual(found)) }
        Summary(found.title, found.line, "Elige formato y calidad", edition.link, .7f) {
            PreviewCover(
                analysis = found,
                opening = previewOpening,
                modifier = Modifier.size(150.u, (146 * .7f).u),
                fallback = { Mascot(Modifier.fillMaxWidth(), mascotScale(edition) * .7f) },
                load = { Engine.cover(found) },
                onPreview = { preview(found) },
            )
        }
        Spacer(Modifier.height(10.u))
        Question(formats, format, chosen, {
            format = it
            chosen.clear()
            chosen.add(it.usual(found))
        }) { option ->
            val whole = !option.choice.id.startsWith("item-")
            if (!format.several || whole) {
                chosen.clear()
                chosen.add(option)
            } else {
                chosen.removeAll { !it.choice.id.startsWith("item-") } // "everything" already includes it
                if (!chosen.remove(option)) chosen.add(option)
            }
        }
        Spacer(Modifier.height(10.u))
        Buttons {
            PlateButton("Cancelar", Modifier.weight(1f).fillMaxHeight()) {
                current?.let(Downloads::cancel)
                leave()
            }
            PlateButton("Descargar", Modifier.weight(1f).fillMaxHeight(), true, 17, chosen.isNotEmpty()) {
                cancelPreview()
                Settings.formats = listOf(format.name) + Settings.formats
                // What is already being downloaded is not started again.
                val going = current != null && current.phase != Phase.CANCELLED && chosen.any(::isCurrent)
                if (current != null && !going) Downloads.cancel(current)
                chosen.filterNot { going && isCurrent(it) }.forEach {
                    job = Downloads.add(this@ShareActivity, Job(found.url, it.choice.id, found, audio = it.audio))
                }
                asking = false
            }
        }
    }

    @Composable
    private fun ColumnScope.Problem(text: String, leave: () -> Unit, needsLogin: Boolean = false, retry: (() -> Unit)? = null) {
        Summary("No se pudo descargar", "", text, LocalEdition.current.error)
        Spacer(Modifier.weight(1f))
        Remedies(needsLogin, leave, retry)
    }

    /** Buttons of an error: asking again or, if the site wants a session, opening it. */
    @Composable
    private fun Remedies(needsLogin: Boolean, leave: () -> Unit, retry: (() -> Unit)?) = Buttons {
        val half = Modifier.weight(1f).fillMaxHeight()
        when {
            retry == null -> PlateButton("Cerrar", half, true, 17, onClick = leave)
            needsLogin -> {
                PlateButton("Reintentar", half, onClick = retry)
                PlateButton("Abrir ajustes", half, true, 17) {
                    Overlays.current = Overlay.SETTINGS
                    startActivity(Intent(this@ShareActivity, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
                    finish()
                }
            }
            else -> {
                PlateButton("Cerrar", half, onClick = leave)
                PlateButton("Reintentar", half, true, 17, onClick = retry)
            }
        }
    }

    @Composable
    private fun Buttons(content: @Composable androidx.compose.foundation.layout.RowScope.() -> Unit) =
        Row(Modifier.fillMaxWidth().height(52.u), Arrangement.spacedBy(12.u), content = content)
}
