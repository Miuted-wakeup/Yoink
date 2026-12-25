package com.descargador

import android.content.ClipData
import android.content.ClipboardManager
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.text.format.DateUtils
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.interaction.MutableInteractionSource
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
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyListScope
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.style.TextAlign
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

/** Panel over the main screen with a title and a close button. */
@Composable
private fun Drawer(title: String, content: @Composable () -> Unit) {
    BoxWithConstraints(Modifier.fillMaxSize().background(Color.Black.copy(alpha = .55f)).clickable(remember { MutableInteractionSource() }, null) {
        Overlays.current = Overlay.NONE
    }) {
        // The art of the panel covers 800 units below its border.
        val top = maxOf(190.u, maxHeight - 800.u)
        Panel(top)
        Column(
            Modifier.fillMaxSize().padding(top = top)
                .clickable(remember { MutableInteractionSource() }, null) {} // presses here do not close it
                .padding(horizontal = MARGIN.u),
        ) {
            Spacer(Modifier.height(30.u))
            Row(Modifier.fillMaxWidth().height(48.u), verticalAlignment = Alignment.CenterVertically) {
                Label(title, Modifier.weight(1f), 24, strong = true, head = true)
                GlyphButton(Glyph.CLOSE) { Overlays.current = Overlay.NONE }
            }
            content()
        }
    }
}

@Composable
private fun bottomSpace() = WindowInsets.navigationBars.asPaddingValues().calculateBottomPadding() + 20.u

// --- Settings ---

@Composable
private fun <T> Picker(label: String, options: List<Pair<T, String>>, value: T, onPick: (T) -> Unit) {
    Column(Modifier.padding(vertical = 6.u)) {
        Label(label)
        Spacer(Modifier.height(6.u))
        Row(Modifier.fillMaxWidth().height(40.u), Arrangement.spacedBy(8.u)) {
            options.forEach { (option, name) -> Chip(name, option == value, Modifier.weight(1f).fillMaxHeight()) { onPick(option) } }
        }
    }
}

@Composable
fun SettingsPanel() = Drawer("Ajustes") {
    val context = LocalContext.current
    val edition = LocalEdition.current
    val scope = rememberCoroutineScope()
    var update by remember { mutableStateOf("") }
    var restart by remember { mutableStateOf(false) }
    val import = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocument()) { uri ->
        Rest.expecting = false
        if (uri != null) context.toast(Sessions.import(context, uri))
    }
    Column(Modifier.verticalScroll(rememberScrollState())) {
        Section("Al compartir")
        Picker("Cuando compartes un link", listOf(true to "Preguntar formato", false to "Descargar directo"), Settings.askOnShare) { Settings.askOnShare = it }
        Picker("Calidad automática de los videos", listOf(720 to "Hasta 720p", 1080 to "Hasta 1080p", 0 to "La mejor"), Settings.shareLimit) { Settings.shareLimit = it }
        Spacer(Modifier.height(12.u))
        Section("Widget")
        Label(
            "Ponlo en tu pantalla de inicio: copias un link, tocas «Pegar link» y eliges el formato sin abrir la app.",
            Modifier.padding(vertical = 6.u), 14, edition.muted, lines = 3,
        )
        WidgetPreview(false)
        Spacer(Modifier.height(10.u))
        Row(Modifier.fillMaxWidth().height(46.u), Arrangement.spacedBy(10.u)) {
            for ((label, small) in listOf("Añadir grande" to false, "Añadir pequeño" to true)) {
                PlateButton(label, Modifier.weight(1f).fillMaxHeight()) {
                    if (!DownloadWidget.pin(context, small)) context.toast("Tu pantalla de inicio solo permite añadirlo desde su menú de widgets.")
                }
            }
        }
        Label(
            "Si no pasa nada, mantén presionada la pantalla de inicio y busca Yoink en Widgets.",
            Modifier.padding(vertical = 6.u), 14, edition.muted, lines = 2,
        )
        Spacer(Modifier.height(8.u))
        Section("Archivos")
        Picker("Formato de video", listOf("mp4", "mkv", "webm").map { it to it.uppercase() }, Settings.videoFormat) { Settings.videoFormat = it }
        Picker("Calidad de audio", listOf("0" to "Mejor", "320" to "320", "192" to "192", "128" to "128"), Settings.audioQuality) { Settings.audioQuality = it }
        Picker("Ver videos y audios", listOf(true to "En Yoink", false to "En otra app"), Settings.ownPlayer) { Settings.ownPlayer = it }
        Spacer(Modifier.height(4.u))
        OptionRow("Guardar metadatos", "título, autor", Settings.metadata) { Settings.metadata = !Settings.metadata }
        OptionRow("Incrustar portada", "", Settings.cover) { Settings.cover = !Settings.cover }
        OptionRow("Subtítulos", "español e inglés", Settings.subtitles) { Settings.subtitles = !Settings.subtitles }
        OptionRow("Listas completas", "playlists", Settings.playlist) { Settings.playlist = !Settings.playlist }
        Spacer(Modifier.height(12.u))
        Section("Sesiones")
        Label(
            "Solo para contenido que pide una cuenta. La sesión se guarda en este celular y se envía únicamente a su sitio. " +
                "En YouTube conviene una cuenta secundaria: Google puede suspender las que descargan mucho.",
            Modifier.padding(vertical = 6.u), 14, edition.muted, lines = 6,
        )
        Sessions.SITES.forEach { site ->
            val open = site.name in Sessions.open
            OptionRow(site.name, if (open) "abierta · toca para cerrar" else "iniciar sesión", open) {
                if (open) Sessions.close(site)
                else context.startActivity(Intent(context, SessionActivity::class.java).putExtra(SessionActivity.SITE, site.name))
            }
        }
        Spacer(Modifier.height(6.u))
        PlateButton("Importar cookies.txt", Modifier.fillMaxWidth().height(46.u)) {
            Rest.expecting = true
            import.launch(arrayOf("text/plain", "application/octet-stream"))
        }
        Spacer(Modifier.height(16.u))
        Section("Versión")
        Label(
            update.ifEmpty { "Yoink ${BuildConfig.VERSION_NAME}${if (Settings.engine.isEmpty()) "" else " · motor ${Settings.engine.substringBefore('-')}"}. Busca actualizaciones si un sitio deja de funcionar." },
            Modifier.padding(vertical = 6.u), 14, edition.muted, lines = 3,
        )
        OptionRow("Autoactualizar", "el motor, y aviso de versión nueva", Settings.autoUpdate) { Settings.autoUpdate = !Settings.autoUpdate }
        Spacer(Modifier.height(6.u))
        val news = Updates.news
        if (news.isNotEmpty()) {
            PlateButton("Novedades de la $news", Modifier.fillMaxWidth().height(46.u), main = true) {
                Notice.markNotified(news)
                Updates.open(context)
            }
            Spacer(Modifier.height(10.u))
        }
        Row(Modifier.fillMaxWidth().height(46.u), Arrangement.spacedBy(10.u)) {
            PlateButton(if (restart) "Reiniciar la app" else "Buscar actualizaciones", Modifier.weight(1f).fillMaxHeight(), main = restart) {
                if (restart) {
                    if (Downloads.active.isEmpty()) restart(context) else context.toast("Espera a que terminen las descargas.")
                } else scope.launch {
                    update = "Buscando…"
                    val (message, changed) = withContext(Dispatchers.IO) {
                        runCatching { Updates.look() }.getOrElse { (it.message ?: "No se pudo actualizar.") to false }
                    }
                    update = message
                    restart = changed
                }
            }
            PlateButton("Copiar registro", Modifier.weight(1f).fillMaxHeight()) {
                context.getSystemService(ClipboardManager::class.java)
                    .setPrimaryClip(ClipData.newPlainText("Registro", Journal.read(context).ifEmpty { "Sin mensajes." }))
                context.toast("Registro copiado.")
            }
        }
        Spacer(Modifier.height(10.u))
        PlateButton("Ver cambios", Modifier.fillMaxWidth().height(46.u)) { Updates.openChanges(context) }
        Spacer(Modifier.height(bottomSpace()))
    }
}

private fun restart(context: Context) {
    context.startActivity(Intent.makeRestartActivityTask(ComponentName(context, MainActivity::class.java)))
    Runtime.getRuntime().exit(0)
}

// --- Downloads ---

@Composable
fun DownloadsPanel() = Drawer("Mis descargas") {
    val context = LocalContext.current
    val edition = LocalEdition.current
    val active = Downloads.active
    val failed = Failures.entries
    val saved = History.present
    if (active.isEmpty() && failed.isEmpty() && saved.isEmpty()) {
        Column(Modifier.fillMaxSize(), Arrangement.Center, Alignment.CenterHorizontally) {
            Mascot(Modifier.fillMaxWidth())
            Label("Todavía no has descargado nada", color = edition.muted)
            Spacer(Modifier.height(120.u))
        }
        return@Drawer
    }
    LazyColumn(Modifier.fillMaxSize()) {
        if (active.isNotEmpty()) heading("En curso")
        items(active, key = { "job-${it.id}" }) { job ->
            Column(Modifier.padding(vertical = 8.u)) {
                Label(job.title, strong = true)
                Spacer(Modifier.height(6.u))
                JobProgress(job)
            }
        }
        if (failed.isNotEmpty()) heading("No se pudieron descargar")
        items(failed, key = { "failed-${it.url}" }) { entry ->
            Column(Modifier.padding(vertical = 8.u)) {
                Label(entry.title, strong = true)
                Label(entry.error, Modifier.padding(top = 4.u), 14.5f, edition.error, lines = 5)
                Row(Modifier.padding(top = 10.u).height(40.u), Arrangement.spacedBy(10.u)) {
                    if (entry.url.isNotEmpty()) PlateButton("Reintentar", Modifier.width(118.u).fillMaxHeight(), true, 14.5f) {
                        Downloads.forget(context, entry.url)
                        Downloads.add(context, Job(entry.url, entry.preset, audio = entry.audio))
                    }
                    if (entry.login) PlateButton("Abrir ajustes", Modifier.width(128.u).fillMaxHeight(), size = 14.5f) {
                        Overlays.current = Overlay.SETTINGS
                    }
                    PlateButton("Quitar", Modifier.width(92.u).fillMaxHeight(), size = 14.5f) { Downloads.forget(context, entry.url) }
                }
            }
        }
        if (saved.isNotEmpty()) heading("Terminadas")
        items(saved, key = { it.uri }) { entry ->
            Row(Modifier.fillMaxWidth().height(62.u), verticalAlignment = Alignment.CenterVertically) {
                Column(Modifier.weight(1f).clickable {
                    if (!Gallery.show(context, Uri.parse(entry.uri), entry.mime, entry.title)) {
                        context.toast("Ese archivo ya no está en el celular.")
                        History.remove(entry.uri)
                    }
                }) {
                    Label(entry.title)
                    Label("${formatSize(entry.size)} · ${DateUtils.getRelativeTimeSpanString(entry.time)}", size = 13.5f, color = edition.muted)
                }
                Spacer(Modifier.width(10.u))
                PlateButton("Compartir", Modifier.size(104.u, 40.u), size = 14.5f) {
                    context.startActivity(Gallery.shareIntent(listOf(Uri.parse(entry.uri)), entry.mime))
                }
            }
        }
        item { Spacer(Modifier.height(bottomSpace())) }
    }
}

private fun LazyListScope.heading(text: String) = item { Section(text, Modifier.padding(top = 8.u)) }
