package com.descargador

import android.content.Context
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.asPaddingValues
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.ime
import androidx.compose.foundation.layout.navigationBars
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBars
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.text.BasicText
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.drawWithContent
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.TextRange
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardCapitalization
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.TextFieldValue
import androidx.compose.ui.text.withStyle
import androidx.compose.ui.unit.max
import kotlin.concurrent.thread

enum class Tone(val colour: Color) {
    TEXT(Color(0xFFEEE8D5)), TITLE(Color(0xFF3CDCC8)), QUIET(Color(0xFF468C96)), MUTED(Color(0xFF6FB3BB)),
    COMMAND(Color(0xFFF2E800)), BRIGHT(Color(0xFF78FFEB)), WARNING(Color(0xFFF2E800)), ERROR(Color(0xFFFF8A5C)),
}

/** Text of the Lain console and its commands; they drive the same actions as the buttons. */
object Console {
    class Line(
        val parts: List<Pair<String, Tone>>,
        val action: String = "",
        val tokens: List<ConsoleToken> = emptyList(),
        val download: ConsoleDownload? = null,
    )

    val KEYS = listOf("pegar", "mp4", "mp3", "gif", "imagen", "carpeta", "ajustes", "cancelar")
    val lines = mutableStateListOf<Line>()
    var input by mutableStateOf(TextFieldValue())
    private val presets = mapOf("mp4" to "best", "mp3" to "mp3", "gif" to "gif", "imagen" to "image")

    init {
        Downloads.onFinished { job ->
            print(
                job.title to Tone.TEXT,
                (if (job.phase == Phase.DONE) "  ok, en tu galería" else "  ${job.status}") to
                    (if (job.phase == Phase.FAILED) Tone.ERROR else Tone.BRIGHT),
            )
        }
        welcome()
    }

    fun print(vararg parts: Pair<String, Tone>, action: String = "") {
        lines.add(Line(parts.toList(), action))
        while (lines.size > 400) lines.removeAt(0)
    }

    fun printTokens(vararg tokens: ConsoleToken) {
        lines.add(Line(emptyList(), tokens = tokens.toList()))
        while (lines.size > 400) lines.removeAt(0)
    }

    fun printDownload(number: Int, entry: History.Entry) {
        lines.add(Line(emptyList(), download = ConsoleDownload(number, entry)))
        while (lines.size > 400) lines.removeAt(0)
    }

    private fun say(text: String, tone: Tone = Tone.TEXT) = print(text to tone)

    private fun welcome() {
        say("present day,", Tone.TITLE)
        say("present time", Tone.TITLE)
        say("")
        say("NAVI · yoink", Tone.QUIET)
        say("by muted", Tone.QUIET)
        say("")
        say("Copia un link y", Tone.TEXT)
        say("toca pegar.", Tone.TEXT)
        say("")
        print("ayuda" to Tone.COMMAND, " muestra los comandos" to Tone.MUTED, action = "run:ayuda")
        say("")
    }

    fun type(text: String) {
        input = TextFieldValue(text, TextRange(text.length))
    }

    /** `run:command`, `type:text` or `pick:number`. */
    fun press(context: Context, action: String) {
        val value = action.substringAfter(':')
        when (action.substringBefore(':')) {
            "run" -> run(context, value)
            "type" -> type(value)
            "pick" -> {
                val words = input.text.split(' ').filter { word -> word.isNotEmpty() && word.all(Char::isDigit) }
                type((if (value in words) words - value else words + value).joinToString(" "))
            }
        }
    }

    fun run(context: Context, text: String) {
        val words = text.trim().split(Regex("\\s+")).filter(String::isNotEmpty)
        input = TextFieldValue()
        if (words.isEmpty() && Finder.analysis == null) return
        print("wired> " to Tone.TITLE, text.trim() to Tone.COMMAND)
        val name = DownloadMedia.normalizeText(words.firstOrNull().orEmpty())
        val rest = words.drop(1).joinToString(" ")
        val links = findLinks(text)
        when {
            words.isEmpty() -> download(context, listOf(Finder.analysis!!.recommended))
            name in presets -> direct(context, name, links)
            name == "pegar" -> paste(context)
            name == "cancelar" -> cancel()
            name == "ajustes" -> Overlays.current = Overlay.SETTINGS
            name == "carpeta" -> ConsoleDownloads.list(rest)
            name == "abrir" -> ConsoleDownloads.open(context, rest)
            name == "compartir" -> ConsoleDownloads.share(context, rest)
            name == "buscar" -> ConsoleDownloads.search(rest)
            name == "mas" -> ConsoleDownloads.more()
            name == "reintentar" -> ConsoleDownloads.retry(context, rest)
            name == "quitar" -> ConsoleDownloads.remove(context, rest)
            name == "actualizar" -> update(context)
            name == "ver" -> see(context)
            name == "ayuda" -> help()
            name == "limpiar" || name == "clear" || name == "cls" -> {
                lines.clear()
                ConsoleDownloads.clear()
                DownloadThumbs.releaseAll()
            }
            name == "tema" -> theme(words.getOrNull(1).orEmpty())
            words.all { it.all(Char::isDigit) } -> pick(context, words.mapNotNull(String::toIntOrNull))
            links.isNotEmpty() -> search(links.first())
            '.' in name && '/' in name -> search(words[0])
            else -> say("${words[0]}: ese comando no existe. Escribe ayuda.", Tone.ERROR)
        }
    }

    private fun help() {
        for ((usage, meaning) in listOf(
            "pegar" to "opciones del link copiado", "1 3" to "baja las opciones 1 y 3", "mp4 <link>" to "directo en video",
            "mp3 <link>" to "directo en audio", "gif <link>" to "directo como GIF", "imagen <link>" to "imagen o miniatura",
            "ver" to "mira el link antes de bajarlo", "carpeta" to "lo que ya bajaste",
            "abrir <n>" to "abre ese archivo", "compartir <n>" to "comparte ese archivo",
            "buscar <texto>" to "busca en tus descargas", "mas" to "muestra 10 más",
            "reintentar" to "reintenta una fallida", "quitar <n>" to "quita de la lista",
            "ajustes" to "formato, calidad y sesión", "actualizar" to "motor y versión nuevos",
            "tema <nombre>" to EDITIONS.joinToString(" ") { it.key }, "limpiar" to "vacía la pantalla", "cancelar" to "detiene las descargas",
        )) print(usage.padEnd(15) to Tone.COMMAND, meaning to Tone.TEXT)
    }

    private fun update(context: Context) {
        if (Updates.news.isNotEmpty()) return Updates.open(context)
        say("Buscando…", Tone.MUTED)
        thread { say(runCatching { Updates.look().first }.getOrElse { it.message ?: "No se pudo actualizar." }) }
    }

    private fun paste(context: Context) {
        val link = copiedText(context)?.let(::findLinks)?.firstOrNull()
        if (link == null) say("No hay ningún link copiado.", Tone.WARNING) else search(link)
    }

    private fun search(link: String) {
        say(link, Tone.MUTED)
        Finder.search(link) { found ->
            if (found == null) {
                say(Finder.message, Tone.ERROR)
                return@search
            }
            print("// ${found.site} · ${found.title}" to Tone.TITLE)
            found.choices.forEachIndexed { index, choice ->
                val detail = if (choice.side > 0) choice.detail.substringAfter("~", "").substringBefore(" · ") else choice.detail
                print(
                    "[${index + 1}] ".padStart(5) to Tone.COMMAND, choice.label.lowercase() to Tone.TEXT,
                    (if (choice.recommended) " *" else "") to Tone.BRIGHT, "  $detail" to Tone.MUTED, action = "pick:${index + 1}",
                )
            }
            say("Toca los números y pulsa Enter.", Tone.QUIET)
            if (found.preview.isNotEmpty()) print("ver" to Tone.COMMAND, " lo muestra antes de bajarlo" to Tone.QUIET, action = "run:ver")
        }
    }

    private fun see(context: Context) = when (Finder.analysis?.preview) {
        null -> say("Pega un link primero.", Tone.WARNING)
        "" -> say("Este sitio no deja verlo antes de bajarlo.", Tone.WARNING)
        else -> Finder.preview(context)
    }

    private fun direct(context: Context, name: String, links: List<String>) {
        val copied = links.ifEmpty { copiedText(context)?.let(::findLinks).orEmpty().take(1) }
        val found = Finder.analysis
        val preset = presets.getValue(name)
        when {
            links.isEmpty() && found != null && (copied.isEmpty() || copied[0] == found.url) -> {
                val choice = if (name == "mp4") found.choices.firstOrNull { it.kind == "video" } else found.pick(preset, 0)
                if (choice == null) say("Este link no se puede bajar como $name.", Tone.WARNING) else download(context, listOf(choice))
            }
            copied.isEmpty() -> {
                say("Copia un link o escríbelo después del comando.", Tone.MUTED)
                type("$name ")
            }
            else -> copied.forEach {
                say(it, Tone.MUTED)
                Downloads.add(context, Job(it, preset))
            }
        }
    }

    private fun pick(context: Context, numbers: List<Int>) {
        val choices = Finder.analysis?.choices
        val wrong = numbers.firstOrNull { it !in 1..(choices?.size ?: 0) }
        when {
            choices == null -> say("Todavía no hay opciones: pega un link primero.", Tone.WARNING)
            wrong != null -> say("$wrong: elige entre 1 y ${choices.size}.", Tone.ERROR)
            else -> download(context, numbers.distinct().map { choices[it - 1] })
        }
    }

    private fun download(context: Context, choices: List<Choice>) {
        val found = Finder.analysis ?: return
        choices.forEach { Downloads.add(context, Job(found.url, it.id, found)) }
    }

    private fun cancel() {
        val active = Downloads.active
        if (Finder.busy) Finder.stop() else if (active.isEmpty()) say("No hay nada que cancelar.", Tone.MUTED)
        active.forEach(Downloads::cancel)
    }

    private fun theme(name: String) {
        if (EDITIONS.any { it.key == name }) Settings.edition = name
        else say("tema: elige entre ${EDITIONS.joinToString { it.key }}.", Tone.WARNING)
    }
}

@Composable
fun ConsoleScreen(onSelect: (Edition) -> Unit) {
    val edition = LocalEdition.current
    val context = LocalContext.current
    val unit = LocalUnit.current
    val focus = remember { FocusRequester() }
    val style = textStyle(15, edition.text)
    val list = rememberLazyListState()
    val active = Downloads.active
    val rows = Console.lines.size + active.size + (if (Finder.busy) 1 else 0) + 1
    LaunchedEffect(rows) { list.animateScrollToItem(rows) }
    DisposableEffect(Unit) {
        onDispose {
            DownloadThumbs.releaseAll()
            History.flushMeta()
        }
    }

    Box(Modifier.fillMaxSize().background(edition.sheet)) {
        Foot()
        Column(Modifier.fillMaxSize()) {
            Tabs(onSelect)
            Box(Modifier.weight(1f).fillMaxWidth().scanlines(unit)) {
                LazyColumn(
                    Modifier.fillMaxSize().padding(horizontal = 18.u)
                        .clickable(remember { MutableInteractionSource() }, null) { focus.requestFocus() },
                    list, verticalArrangement = Arrangement.spacedBy(3.u),
                ) {
                    item { Spacer(Modifier.height(14.u)) }
                    itemsIndexed(Console.lines) { _, line ->
                        when {
                            line.download != null -> ConsoleDownloadRow(line.download, style) {
                                Console.run(context, "abrir ${line.download.number}")
                            }
                            line.tokens.isNotEmpty() -> Row(Modifier.fillMaxWidth().padding(vertical = 3.u), verticalAlignment = Alignment.CenterVertically) {
                                line.tokens.forEach { token ->
                                    BasicText(
                                        buildAnnotatedString { withStyle(SpanStyle(token.tone.colour)) { append(token.text) } },
                                        if (token.action.isEmpty()) Modifier else Modifier.clickable { Console.press(context, token.action) }.padding(vertical = 2.u),
                                        style,
                                    )
                                }
                            }
                            else -> BasicText(
                                buildAnnotatedString {
                                    if (line.parts.all { it.first.isEmpty() }) append(" ")
                                    line.parts.forEach { (text, tone) -> withStyle(SpanStyle(tone.colour)) { append(text) } }
                                },
                                Modifier.fillMaxWidth().then(
                                    if (line.action.isEmpty()) Modifier else Modifier.clickable { Console.press(context, line.action) }.padding(vertical = 5.u)
                                ),
                                style,
                            )
                        }
                    }
                    if (Finder.busy) item {
                        Column {
                            Label(if (!Engine.ready) "iniciando motor" else "analizando", color = edition.muted, size = 15)
                            Progress(-1f)
                        }
                    }
                    items(active.size) { index ->
                        val job = active[index]
                        Column {
                            Label("${job.title} · ${job.status}", size = 15, color = edition.muted)
                            Row {
                                Progress(job.percent)
                                Label(if (job.percent >= 0) " ${job.percent.toInt()}%" else "", size = 14)
                            }
                        }
                    }
                    item {
                        Row(Modifier.padding(top = 6.u, bottom = 12.u)) {
                            Label("wired> ", size = 15, color = edition.accent)
                            BasicTextField(
                                Console.input, { Console.input = it }, Modifier.weight(1f).focusRequester(focus), singleLine = true,
                                textStyle = style.copy(color = Tone.COMMAND.colour), cursorBrush = SolidColor(edition.accent),
                                keyboardOptions = KeyboardOptions(KeyboardCapitalization.None, false, KeyboardType.Uri, ImeAction.Go),
                                keyboardActions = KeyboardActions(onGo = { Console.run(context, Console.input.text) }),
                            )
                        }
                    }
                }
                // The NAVI only shows while there is room next to the greeting.
                if (Console.lines.size <= 12 && Console.lines.none { it.download != null || it.tokens.isNotEmpty() } && active.isEmpty() && !Finder.busy) {
                    Navi(Modifier.align(Alignment.TopEnd))
                }
            }
            Keys()
        }
    }
}

@Composable
private fun Tabs(onSelect: (Edition) -> Unit) {
    val current = LocalEdition.current
    val status = WindowInsets.statusBars.asPaddingValues().calculateTopPadding()
    Row(Modifier.fillMaxWidth().background(Color(0xFF2E2E2E)).padding(top = max(status, 30.u)).height(50.u)) {
        EDITIONS.forEach { edition ->
            val on = edition.key == current.key
            Box(
                Modifier.weight(if (on) 1.9f else 1f).fillMaxHeight().background(if (on) current.sheet else Color.Transparent)
                    .clickable { onSelect(edition) }.semantics { contentDescription = "Edición ${edition.label}" },
                Alignment.CenterStart,
            ) {
                Sprite("sprite_${edition.key}.png", edition.spriteFrames, Modifier.offset(x = 12.u).size(42.u))
                if (on) Label("lain", Modifier.padding(start = 62.u), 15, Color.White)
            }
        }
    }
}

@Composable
private fun Navi(modifier: Modifier) {
    val edition = LocalEdition.current
    val unit = LocalUnit.current
    Column(modifier.padding(top = 18.u, end = 22.u), horizontalAlignment = Alignment.CenterHorizontally) {
        Box(Modifier.size(162.u, 175.u).border(unit, edition.line).drawWithContent {
            drawContent()
            val n = unit.toPx()
            for (x in listOf(0f, size.width)) for (y in listOf(0f, size.height)) {
                val inwards = Offset(if (x == 0f) 15 * n else -15 * n, if (y == 0f) 15 * n else -15 * n)
                drawLine(Tone.BRIGHT.colour, Offset(x, y), Offset(x + inwards.x, y), 2.4f * n)
                drawLine(Tone.BRIGHT.colour, Offset(x, y), Offset(x, y + inwards.y), 2.4f * n)
            }
        }.padding(5.u)) {
            Sprite("glitch_lain.webp", 24, Modifier.fillMaxSize().scanlines(unit), 240, true, 6)
        }
        Spacer(Modifier.height(6.u))
        Label("NAVI", size = 13.5f, color = Tone.QUIET.colour)
    }
}

@Composable
private fun Keys() {
    val context = LocalContext.current
    val keyboard = WindowInsets.ime.asPaddingValues().calculateBottomPadding()
    val bar = WindowInsets.navigationBars.asPaddingValues().calculateBottomPadding()
    Column(Modifier.padding(horizontal = 12.u).padding(bottom = max(keyboard, bar) + 10.u), Arrangement.spacedBy(8.u)) {
        Console.KEYS.chunked(4).forEach { row ->
            Row(Modifier.fillMaxWidth().height(44.u), Arrangement.spacedBy(8.u)) {
                row.forEach { key ->
                    PlateButton(key, Modifier.weight(1f).fillMaxHeight(), size = 14.5f) { Console.run(context, key) }
                }
            }
        }
    }
}
