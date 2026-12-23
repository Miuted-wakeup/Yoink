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
    val edition = LocalEdition.current
    Column(Modifier.padding(vertical = 6.u)) {
        Label(label)
        Spacer(Modifier.height(6.u))
        Row(Modifier.fillMaxWidth().height(40.u), Arrangement.spacedBy(8.u)) {
            options.forEach { (option, name) ->
                val on = option == value
                Box(
                    Modifier.weight(1f).fillMaxHeight()
                        .plate(if (on) edition.accent else edition.button, if (on) mix(edition.accent, edition.text, .25f) else edition.line)
                        .clickable { onPick(option) },
                    Alignment.Center,
                ) { Label(name, Modifier.padding(horizontal = 4.u), 14.5f, if (on) edition.onAccent else edition.text, strong = on, align = TextAlign.Center) }
            }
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
        if (uri != null) context.toast(Sessions.import(context, uri))
    }
    Column(Modifier.verticalScroll(rememberScrollState())) {
        Section("Al compartir")
        Picker("Cuando compartes un link", listOf(false to "Descargar directo", true to "Preguntarme"), Settings.askOnShare) { Settings.askOnShare = it }
        Picker("Calidad automática de los videos", listOf(720 to "Hasta 720p", 1080 to "Hasta 1080p", 0 to "La mejor"), Settings.shareLimit) { Settings.shareLimit = it }
        Spacer(Modifier.height(12.u))
        Section("Archivos")
        Picker("Formato de video", listOf("mp4", "mkv", "webm").map { it to it.uppercase() }, Settings.videoFormat) { Settings.videoFormat = it }
        Picker("Calidad de audio", listOf("0" to "Mejor", "320" to "320", "192" to "192", "128" to "128"), Settings.audioQuality) { Settings.audioQuality = it }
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
        PlateButton("Importar cookies.txt", Modifier.fillMaxWidth().height(46.u)) { import.launch(arrayOf("text/plain", "application/octet-stream")) }
        Spacer(Modifier.height(16.u))
        Section("Motor")
        Label(
            update.ifEmpty { "Versión ${Engine.version.ifEmpty { "…" }}. Actualízalo si un sitio deja de funcionar." },
            Modifier.padding(vertical = 6.u), 14, edition.muted, lines = 3,
        )
        Row(Modifier.fillMaxWidth().height(46.u), Arrangement.spacedBy(10.u)) {
            PlateButton(if (restart) "Reiniciar la app" else "Buscar actualización", Modifier.weight(1f).fillMaxHeight(), main = restart) {
                if (restart) {
                    if (Downloads.active.isEmpty()) restart(context) else context.toast("Espera a que terminen las descargas.")
                } else scope.launch {
                    update = "Buscando…"
                    val (message, changed) = withContext(Dispatchers.IO) {
                        runCatching { Engine.update() }.getOrElse { (it.message ?: "No se pudo actualizar.") to false }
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
    val saved = History.entries
    if (active.isEmpty() && saved.isEmpty()) {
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
        if (saved.isNotEmpty()) heading("Terminadas")
        items(saved, key = { it.uri }) { entry ->
            Row(Modifier.fillMaxWidth().height(62.u), verticalAlignment = Alignment.CenterVertically) {
                Column(Modifier.weight(1f).clickable {
                    if (!Gallery.open(context, Uri.parse(entry.uri), entry.mime)) {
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
