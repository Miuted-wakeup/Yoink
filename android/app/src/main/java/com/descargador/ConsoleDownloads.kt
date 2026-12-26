package com.descargador

import android.content.Context
import android.net.Uri
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.text.BasicText
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.text.withStyle
import kotlin.math.min

/** Data carried by a console line that represents one downloaded file with a thumbnail. */
data class ConsoleDownload(val number: Int, val entry: History.Entry)

/** One styled span in a multi-action console line (e.g. tappable filters or retry/remove actions). */
data class ConsoleToken(val text: String, val tone: Tone, val action: String = "")

/** Console implementation of `carpeta`, `abrir`, `compartir`, `buscar`, `mas`, `reintentar`, and `quitar`. */
object ConsoleDownloads {
    private const val PAGE_SIZE = 10

    private var lastResults: List<History.Entry> = emptyList()
    private var shownCount: Int = 0
    private var lastFailed: List<Failures.Entry> = emptyList()
    private var lastFilter: DownloadKind? = null

    fun clear() {
        lastResults = emptyList()
        shownCount = 0
        lastFailed = emptyList()
        lastFilter = null
    }

    /** Prints active, failed, and finished downloads directly inside the Lain console. */
    fun list(filterArg: String = "") {
        val norm = DownloadMedia.normalizeText(filterArg.trim())
        val filter = when (norm) {
            "", "todo", "todos", "todas" -> null
            "video", "videos" -> DownloadKind.VIDEO
            "musica", "audio", "audios", "cancion", "canciones" -> DownloadKind.MUSIC
            "foto", "fotos", "imagen", "imagenes", "gif", "gifs" -> DownloadKind.PHOTO
            else -> {
                Console.print("carpeta: filtro desconocido ($filterArg). Usa videos, musica o fotos." to Tone.WARNING)
                return
            }
        }
        lastFilter = filter

        val active = Downloads.active
        val failed = Failures.entries.toList()
        val allSaved = History.present
        if (filter == null) {
            printActive(active)
            printFailed(failed)
        } else {
            lastFailed = failed
        }

        val filtered = if (filter == null) allSaved else allSaved.filter { DownloadMedia.downloadKind(it.mime, it.title) == filter }
        lastResults = filtered
        shownCount = 0

        if (filtered.isEmpty()) {
            if (allSaved.isEmpty() && active.isEmpty() && failed.isEmpty()) {
                Console.print("// todavía no has descargado nada" to Tone.QUIET)
            } else if (filter != null) {
                val emptyWord = when (filter) {
                    DownloadKind.VIDEO -> "videos"
                    DownloadKind.MUSIC -> "canciones"
                    DownloadKind.PHOTO -> "fotos"
                }
                Console.print("// no hay $emptyWord en tus descargas" to Tone.QUIET)
                printFilters(allSaved, filter)
            }
            return
        }

        val countWord = when (filter) {
            DownloadKind.VIDEO -> if (filtered.size == 1) "1 video" else "${filtered.size} videos"
            DownloadKind.MUSIC -> if (filtered.size == 1) "1 canción" else "${filtered.size} canciones"
            DownloadKind.PHOTO -> if (filtered.size == 1) "1 foto" else "${filtered.size} fotos"
            null -> if (filtered.size == 1) "1 archivo" else "${filtered.size} archivos"
        }
        Console.print("// $countWord · toca uno para abrirlo" to Tone.TITLE)
        printNextPage()
        printFilters(allSaved, filter)
        printMoreHint()
    }

    /** Prints the next 10 items from the last `carpeta` or `buscar` output. */
    fun more() {
        if (lastResults.isEmpty()) {
            Console.print("Primero escribe carpeta o buscar." to Tone.WARNING)
            return
        }
        if (shownCount >= lastResults.size) {
            Console.print("// ya se mostraron todos (${lastResults.size})" to Tone.QUIET)
            return
        }
        printNextPage()
        printMoreHint()
    }

    /** Searches finished downloads by title, artist, site, or file type (accent- and case-insensitive). */
    fun search(query: String) {
        val raw = query.trim()
        if (raw.isEmpty()) {
            Console.print("Escribe qué buscar. Ejemplo: buscar pan" to Tone.WARNING)
            return
        }
        val needle = DownloadMedia.normalizeText(raw)
        val matches = History.present.filter { entry ->
            val haystack = listOf(
                DownloadMedia.cleanTitle(entry.title),
                entry.artist,
                entry.site,
                DownloadMedia.formatFileType(entry.mime, entry.title),
            ).joinToString(" ")
            DownloadMedia.normalizeText(haystack).contains(needle)
        }
        lastFilter = null
        lastResults = matches
        shownCount = 0
        if (matches.isEmpty()) {
            Console.print("// sin resultados para \"$raw\"" to Tone.QUIET)
            return
        }
        val word = if (matches.size == 1) "1 resultado" else "${matches.size} resultados"
        Console.print("// $word para \"$raw\" · toca uno para abrirlo" to Tone.TITLE)
        printNextPage()
        printMoreHint()
    }

    /** Opens download #arg from the last printed list, or shows `carpeta` when no number is given. */
    fun open(context: Context, arg: String) {
        if (arg.isBlank()) {
            list()
            return
        }
        val entry = resolveResult(arg, "abrir") ?: return
        val uri = Uri.parse(entry.uri)
        when {
            !Gallery.exists(context, uri) -> {
                Console.print("Ese archivo ya no está en el celular." to Tone.ERROR)
                History.remove(entry.uri)
            }
            !Gallery.show(context, uri, entry.mime, entry.title) -> {
                Console.print("No hay una app para abrirlo." to Tone.WARNING)
            }
        }
    }

    /** Shares download #arg from the last printed list. */
    fun share(context: Context, arg: String) {
        if (arg.isBlank()) {
            Console.print("Indica el número. Ejemplo: compartir 1" to Tone.WARNING)
            return
        }
        val entry = resolveResult(arg, "compartir") ?: return
        val uri = Uri.parse(entry.uri)
        if (!Gallery.exists(context, uri)) {
            Console.print("Ese archivo ya no está en el celular." to Tone.ERROR)
            History.remove(entry.uri)
            return
        }
        context.startActivity(Gallery.shareIntent(listOf(uri), entry.mime))
    }

    /** Retries a failed download (`reintentar`, `reintentar 1`, or `reintentar f1`). */
    fun retry(context: Context, arg: String) {
        val currentFailed = if (lastFailed.isNotEmpty()) lastFailed else Failures.entries.toList()
        if (currentFailed.isEmpty()) {
            Console.print("No hay descargas fallidas para reintentar." to Tone.QUIET)
            return
        }
        val target = if (arg.isBlank()) {
            if (currentFailed.size == 1) currentFailed.first()
            else {
                Console.print("Indica cuál reintentar: reintentar f1..f${currentFailed.size}." to Tone.WARNING)
                return
            }
        } else {
            val number = arg.trim().removePrefix("f").removePrefix("F").toIntOrNull()
            if (number == null || number !in 1..currentFailed.size) {
                Console.print("$arg: no hay una descarga fallida con ese número (1..${currentFailed.size})." to Tone.ERROR)
                return
            }
            currentFailed[number - 1]
        }
        if (target.url.isEmpty()) {
            Console.print("Esa descarga no tiene link para reintentar." to Tone.ERROR)
            return
        }
        Downloads.forget(context, target.url)
        lastFailed = Failures.entries.toList()
        Downloads.add(context, Job(target.url, target.preset, audio = target.audio))
        Console.print("reintentando: ${target.title}" to Tone.BRIGHT)
    }

    /** Removes a failed download (`quitar f1`) or removes a finished item from the list without deleting the file. */
    fun remove(context: Context, arg: String) {
        val trimmed = arg.trim()
        if (trimmed.startsWith("f", ignoreCase = true) && trimmed.length > 1) {
            val currentFailed = if (lastFailed.isNotEmpty()) lastFailed else Failures.entries.toList()
            val number = trimmed.drop(1).toIntOrNull()
            if (number == null || number !in 1..currentFailed.size) {
                Console.print("$trimmed: no hay una descarga fallida con ese número." to Tone.ERROR)
                return
            }
            val target = currentFailed[number - 1]
            Downloads.forget(context, target.url)
            lastFailed = Failures.entries.toList()
            Console.print("quitada de fallidas: ${target.title}" to Tone.MUTED)
            return
        }
        if (trimmed.isEmpty()) {
            val currentFailed = if (lastFailed.isNotEmpty()) lastFailed else Failures.entries.toList()
            if (currentFailed.size == 1) {
                val target = currentFailed.first()
                Downloads.forget(context, target.url)
                lastFailed = Failures.entries.toList()
                Console.print("quitada de fallidas: ${target.title}" to Tone.MUTED)
            } else {
                Console.print("Indica el número: quitar 1 (o quitar f1 para fallidas)." to Tone.WARNING)
            }
            return
        }
        val number = trimmed.toIntOrNull()
        if (number == null) {
            Console.print("$trimmed: usa el número de la lista." to Tone.ERROR)
            return
        }
        if (lastResults.isNotEmpty() && number in 1..shownCount) {
            val entry = lastResults[number - 1]
            History.remove(entry.uri)
            Console.print("quitada de la lista: ${DownloadMedia.cleanTitle(entry.title)} (sigue en tu galería)" to Tone.MUTED)
            return
        }
        val currentFailed = if (lastFailed.isNotEmpty()) lastFailed else Failures.entries.toList()
        if (lastResults.isEmpty() && number in 1..currentFailed.size) {
            val target = currentFailed[number - 1]
            Downloads.forget(context, target.url)
            lastFailed = Failures.entries.toList()
            Console.print("quitada de fallidas: ${target.title}" to Tone.MUTED)
            return
        }
        val message = if (shownCount == 0) "Primero escribe carpeta o buscar."
        else "$number: no existe en la última lista (1..$shownCount)."
        Console.print(message to Tone.ERROR)
    }

    private fun resolveResult(arg: String, command: String): History.Entry? {
        if (shownCount == 0 || lastResults.isEmpty()) {
            Console.print("No hay una lista activa. Escribe carpeta primero." to Tone.WARNING)
            return null
        }
        val number = arg.trim().toIntOrNull()
        if (number == null) {
            Console.print("$command: indica un número entre 1 y $shownCount." to Tone.ERROR)
            return null
        }
        if (number !in 1..shownCount) {
            val hint = if (number in (shownCount + 1)..lastResults.size) " Escribe mas para ver más." else ""
            Console.print("$number: no existe en la última lista (1..$shownCount).$hint" to Tone.ERROR)
            return null
        }
        return lastResults[number - 1]
    }

    private fun printActive(active: List<Job>) {
        if (active.isEmpty()) return
        Console.print("// en curso (${active.size})" to Tone.TITLE)
        active.forEach { job ->
            val pct = if (job.percent >= 0) " ${job.percent.toInt()}%" else ""
            Console.print("  ${job.title}" to Tone.TEXT)
            Console.printTokens(
                ConsoleToken("  ${job.status}$pct  ", Tone.MUTED),
                ConsoleToken("cancelar", Tone.WARNING, "run:cancelar"),
            )
        }
    }

    private fun printFailed(failed: List<Failures.Entry>) {
        lastFailed = failed
        if (failed.isEmpty()) return
        Console.print("// no se pudieron descargar (${failed.size})" to Tone.TITLE)
        failed.forEachIndexed { index, entry ->
            val tag = "f${index + 1}"
            Console.print("$tag  " to Tone.ERROR, entry.title to Tone.TEXT)
            if (entry.error.isNotBlank()) Console.print("    ${entry.error}" to Tone.ERROR)
            val tokens = buildList {
                add(ConsoleToken("    ", Tone.QUIET))
                if (entry.url.isNotEmpty()) {
                    add(ConsoleToken("reintentar", Tone.COMMAND, "run:reintentar $tag"))
                    add(ConsoleToken(" · ", Tone.QUIET))
                }
                add(ConsoleToken("quitar", Tone.WARNING, "run:quitar $tag"))
                if (entry.login) {
                    add(ConsoleToken(" · ", Tone.QUIET))
                    add(ConsoleToken("ajustes", Tone.COMMAND, "run:ajustes"))
                }
            }
            Console.printTokens(*tokens.toTypedArray())
        }
    }

    private fun printNextPage() {
        val start = shownCount
        val end = min(start + PAGE_SIZE, lastResults.size)
        for (index in start until end) {
            Console.printDownload(index + 1, lastResults[index])
        }
        shownCount = end
    }

    private fun printMoreHint() {
        val remaining = lastResults.size - shownCount
        if (remaining > 0) {
            val next = min(PAGE_SIZE, remaining)
            Console.print(
                "mas: " to Tone.COMMAND,
                "muestra $next más" to Tone.MUTED,
                action = "run:mas",
            )
        }
    }

    private fun printFilters(allSaved: List<History.Entry>, active: DownloadKind?) {
        val kinds = DownloadKind.entries.filter { kind -> allSaved.any { DownloadMedia.downloadKind(it.mime, it.title) == kind } }
        if (active == null && kinds.size < 2) return
        if (kinds.isEmpty()) return
        val choices = buildList {
            if (active != null) add("todo" to "todo")
            kinds.forEach { kind ->
                if (kind != active) {
                    val cmd = when (kind) {
                        DownloadKind.VIDEO -> "videos"
                        DownloadKind.MUSIC -> "musica"
                        DownloadKind.PHOTO -> "fotos"
                    }
                    add(cmd to cmd)
                }
            }
        }
        val tokens = buildList {
            add(ConsoleToken("filtros: ", Tone.QUIET))
            choices.forEachIndexed { idx, (label, cmd) ->
                if (idx > 0) add(ConsoleToken(" · ", Tone.QUIET))
                add(ConsoleToken(label, Tone.COMMAND, "run:carpeta $cmd"))
            }
        }
        Console.printTokens(*tokens.toTypedArray())
    }
}

/** One downloaded file row inside the Lain console with an untinted real thumbnail and console border. */
@Composable
fun ConsoleDownloadRow(item: ConsoleDownload, style: TextStyle, onOpen: () -> Unit) {
    val context = LocalContext.current
    val edition = LocalEdition.current
    val unit = LocalUnit.current
    val live = History.entries.firstOrNull { it.uri == item.entry.uri } ?: item.entry
    val kind = remember(live.mime, live.title) { DownloadMedia.downloadKind(live.mime, live.title) }
    val uri = remember(live.uri) { Uri.parse(live.uri) }
    val thumbSide = with(LocalDensity.current) { 74.u.roundToPx().coerceIn(120, 180) }
    val thumbKey = remember(live.uri, thumbSide) { DownloadThumbs.key(live.uri, thumbSide) }
    val title = remember(live.title) { DownloadMedia.cleanTitle(live.title) }
    val meta = remember(live.site, live.mime, live.title, live.duration, live.size) { DownloadMedia.consoleMeta(live) }

    LaunchedEffect(live.uri, live.duration) {
        DownloadMedia.ensureMetadata(context, live)
    }

    val cached = remember(thumbKey) { DownloadThumbs.peek(thumbKey) }
    DisposableEffect(thumbKey) {
        DownloadThumbs.pin(thumbKey)
        onDispose { DownloadThumbs.unpin(thumbKey) }
    }

    Row(
        Modifier.fillMaxWidth()
            .clickable(role = Role.Button, onClick = onOpen)
            .padding(vertical = 4.u),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Box(
            Modifier.size(74.u, 42.u)
                .border(unit, edition.line)
                .padding(1.u),
        ) {
            val music = kind == DownloadKind.MUSIC
            val placeholder = if (music) mix(edition.sheet, edition.accent, 0.25f) else edition.field
            Cover(
                key = thumbKey,
                name = DownloadMedia.formatFileType(live.mime, live.title),
                modifier = Modifier.fillMaxSize(),
                placeholderColor = placeholder,
                initial = cached,
                empty = if (music) {
                    { GlyphMark(Glyph.NOTE, edition.accent, Modifier.size(20.u)) }
                } else null,
                load = {
                    if (cached != null) cached else DownloadThumbs.load(context, uri, live.mime, thumbSide)
                },
            )
        }
        Spacer(Modifier.width(10.u))
        Row(Modifier.weight(1f), verticalAlignment = Alignment.Top) {
            BasicText(
                "${item.number}",
                Modifier.width(if (item.number >= 100) 36.u else 28.u),
                style.copy(color = Tone.COMMAND.colour),
                maxLines = 1,
            )
            Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(1.u)) {
                val head = buildAnnotatedString {
                    withStyle(SpanStyle(Tone.TEXT.colour)) { append(title) }
                    if (kind == DownloadKind.MUSIC && live.artist.isNotEmpty()) {
                        withStyle(SpanStyle(Tone.MUTED.colour)) { append(" · ${live.artist}") }
                    }
                }
                BasicText(head, style = style, maxLines = 2, overflow = TextOverflow.Ellipsis)
                if (meta.isNotEmpty()) {
                    BasicText(
                        buildAnnotatedString {
                            withStyle(SpanStyle(Tone.MUTED.colour)) { append(meta) }
                        },
                        style = style.copy(fontSize = style.fontSize * 0.88f),
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis,
                    )
                }
            }
        }
    }
}
