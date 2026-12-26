package com.descargador

import android.net.Uri
import androidx.activity.compose.BackHandler
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.semantics.Role

private val BADGE_BG = Color.Black.copy(alpha = 0.78f)
private val BADGE_INK = Color(0xFFF5F5F5)

/** Downloads drawer for the five normal editions: thumbnails, filters, date groups, and overflow menu. */
@Composable
fun DownloadsPanel() {
    val context = LocalContext.current
    val edition = LocalEdition.current
    val active = Downloads.active
    val failed = Failures.entries
    val saved = History.present

    var filter by remember { mutableStateOf<DownloadKind?>(null) }
    var menuEntry by remember { mutableStateOf<History.Entry?>(null) }

    DisposableEffect(Unit) {
        onDispose {
            DownloadThumbs.releaseAll()
            History.flushMeta()
        }
    }

    val availableKinds = remember(saved) {
        DownloadKind.entries.filter { kind -> saved.any { DownloadMedia.downloadKind(it.mime, it.title) == kind } }
    }
    val activeFilter = filter?.takeIf { it in availableKinds }
    if (filter != null && activeFilter == null) filter = null

    val filtered = remember(saved, activeFilter) {
        if (activeFilter == null) saved else saved.filter { DownloadMedia.downloadKind(it.mime, it.title) == activeFilter }
    }
    val grouped = remember(filtered) {
        DateBucket.entries.mapNotNull { bucket ->
            val items = filtered.filter { DownloadMedia.dateBucket(it.time) == bucket }
            if (items.isEmpty()) null else bucket to items
        }
    }

    Drawer(
        title = "Mis descargas",
        overlay = {
            menuEntry?.let { entry ->
                EntryMenu(
                    entry = entry,
                    onShare = {
                        menuEntry = null
                        val uri = Uri.parse(entry.uri)
                        if (!Gallery.exists(context, uri)) {
                            context.toast("Ese archivo ya no está en el celular.")
                            History.remove(entry.uri)
                        } else {
                            context.startActivity(Gallery.shareIntent(listOf(uri), entry.mime))
                        }
                    },
                    onRemove = {
                        menuEntry = null
                        History.remove(entry.uri)
                        context.toast("Quitada de la lista. El archivo sigue en tu galería.")
                    },
                    onDismiss = { menuEntry = null },
                )
            }
        },
    ) {
        if (active.isEmpty() && failed.isEmpty() && saved.isEmpty()) {
            Column(Modifier.fillMaxSize(), Arrangement.Center, Alignment.CenterHorizontally) {
                Mascot(Modifier.fillMaxWidth())
                Label("Todavía no has descargado nada", color = edition.muted)
                Spacer(Modifier.height(120.u))
            }
            return@Drawer
        }

        if (availableKinds.size > 1) {
            Row(
                Modifier.fillMaxWidth().padding(top = 6.u, bottom = 8.u).height(38.u),
                Arrangement.spacedBy(8.u),
            ) {
                Chip("Todo", activeFilter == null, Modifier.weight(1f).fillMaxHeight(), 14) { filter = null }
                availableKinds.forEach { kind ->
                    Chip(kind.label, activeFilter == kind, Modifier.weight(1f).fillMaxHeight(), 14) { filter = kind }
                }
            }
        }

        val rowThumbSide = with(LocalDensity.current) { 150.u.roundToPx().coerceIn(220, 360) }
        val jobThumbSide = with(LocalDensity.current) { 108.u.roundToPx().coerceIn(160, 260) }

        LazyColumn(Modifier.fillMaxSize()) {
            if (active.isNotEmpty()) {
                item(key = "sec-active") { Section("En curso", Modifier.padding(top = 8.u, bottom = 4.u)) }
                items(active, key = { "job-${it.id}" }) { job ->
                    ActiveJobRow(job, jobThumbSide)
                }
            }

            if (failed.isNotEmpty() && activeFilter == null) {
                item(key = "sec-failed") { Section("No se pudieron descargar", Modifier.padding(top = 8.u, bottom = 4.u)) }
                items(failed, key = { "failed-${it.url}" }) { entry ->
                    FailedEntryRow(entry, jobThumbSide)
                }
            }

            grouped.forEach { (bucket, entries) ->
                item(key = "sec-${bucket.name}") {
                    Section(bucket.label, Modifier.padding(top = 10.u, bottom = 4.u))
                }
                items(entries, key = { it.uri }) { entry ->
                    DownloadRow(
                        entry = entry,
                        thumbSide = rowThumbSide,
                        onOpen = {
                            val uri = Uri.parse(entry.uri)
                            when {
                                !Gallery.exists(context, uri) -> {
                                    context.toast("Ese archivo ya no está en el celular.")
                                    History.remove(entry.uri)
                                }
                                !Gallery.show(context, uri, entry.mime, entry.title) -> {
                                    context.toast("No hay una app para abrirlo.")
                                }
                            }
                        },
                        onMenu = { menuEntry = entry },
                    )
                }
            }

            item(key = "bottom-space") { Spacer(Modifier.height(bottomSpace())) }
        }
    }
}

@Composable
private fun ActiveJobRow(job: Job, thumbSide: Int) {
    val context = LocalContext.current
    val analysis = job.analysis
    val shared = job.shared
    Column(Modifier.padding(vertical = 8.u)) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            if (analysis != null) {
                Cover("job-${analysis.id}", "", Modifier.width(108.u).height(61.u)) {
                    DownloadThumbs.loadJobCover(analysis)
                }
                Spacer(Modifier.width(12.u))
            } else if (shared != null) {
                val thumbKey = DownloadThumbs.key(shared.toString(), thumbSide)
                val cached = remember(thumbKey) { DownloadThumbs.peek(thumbKey) }
                DisposableEffect(thumbKey) {
                    DownloadThumbs.pin(thumbKey)
                    onDispose { DownloadThumbs.unpin(thumbKey) }
                }
                Cover(thumbKey, "", Modifier.width(108.u).height(61.u), initial = cached) {
                    DownloadThumbs.load(context, shared, "", thumbSide)
                }
                Spacer(Modifier.width(12.u))
            }
            Label(job.title, Modifier.weight(1f), strong = true, lines = 2)
        }
        Spacer(Modifier.height(6.u))
        JobProgress(job)
    }
}

@Composable
private fun FailedEntryRow(entry: Failures.Entry, thumbSide: Int) {
    val context = LocalContext.current
    val edition = LocalEdition.current
    val matchingJob = remember(entry.url) { Downloads.jobs.lastOrNull { it.url == entry.url && (it.analysis != null || it.shared != null) } }
    val analysis = matchingJob?.analysis
    val shared = matchingJob?.shared
    Column(Modifier.padding(vertical = 8.u)) {
        Row(verticalAlignment = Alignment.Top) {
            if (analysis != null) {
                Cover("fail-${analysis.id}", "", Modifier.width(108.u).height(61.u)) {
                    DownloadThumbs.loadJobCover(analysis)
                }
                Spacer(Modifier.width(12.u))
            } else if (shared != null) {
                val thumbKey = DownloadThumbs.key(shared.toString(), thumbSide)
                val cached = remember(thumbKey) { DownloadThumbs.peek(thumbKey) }
                DisposableEffect(thumbKey) {
                    DownloadThumbs.pin(thumbKey)
                    onDispose { DownloadThumbs.unpin(thumbKey) }
                }
                Cover(thumbKey, "", Modifier.width(108.u).height(61.u), initial = cached) {
                    DownloadThumbs.load(context, shared, "", thumbSide)
                }
                Spacer(Modifier.width(12.u))
            }
            Column(Modifier.weight(1f)) {
                Label(entry.title, strong = true, lines = 2)
                Label(entry.error, Modifier.padding(top = 4.u), 14.5f, edition.error, lines = 5)
            }
        }
        Row(Modifier.padding(top = 10.u).height(40.u), Arrangement.spacedBy(10.u)) {
            if (entry.url.isNotEmpty()) PlateButton("Reintentar", Modifier.width(118.u).fillMaxHeight(), true, 14.5f) {
                Downloads.forget(context, entry.url)
                Downloads.add(context, Job(entry.url, entry.preset, audio = entry.audio))
            }
            if (entry.login) PlateButton("Abrir ajustes", Modifier.width(128.u).fillMaxHeight(), size = 14.5f) {
                Overlays.current = Overlay.SETTINGS
            }
            PlateButton("Quitar", Modifier.width(92.u).fillMaxHeight(), size = 14.5f) {
                Downloads.forget(context, entry.url)
            }
        }
    }
}

@Composable
private fun DownloadRow(
    entry: History.Entry,
    thumbSide: Int,
    onOpen: () -> Unit,
    onMenu: () -> Unit,
) {
    val context = LocalContext.current
    val edition = LocalEdition.current
    val kind = remember(entry.mime, entry.title) { DownloadMedia.downloadKind(entry.mime, entry.title) }
    val uri = remember(entry.uri) { Uri.parse(entry.uri) }
    val thumbKey = remember(entry.uri, thumbSide) { DownloadThumbs.key(entry.uri, thumbSide) }
    val badge = remember(entry.mime, entry.title, entry.duration) { DownloadMedia.badgeText(entry) }
    val meta = remember(entry.site, entry.mime, entry.title, entry.size) { DownloadMedia.rowMeta(entry) }
    val title = remember(entry.title) { DownloadMedia.cleanTitle(entry.title) }

    LaunchedEffect(entry.uri, entry.duration) {
        DownloadMedia.ensureMetadata(context, entry)
    }

    val cached = remember(thumbKey) { DownloadThumbs.peek(thumbKey) }
    DisposableEffect(thumbKey) {
        DownloadThumbs.pin(thumbKey)
        onDispose { DownloadThumbs.unpin(thumbKey) }
    }

    Row(
        Modifier.fillMaxWidth().padding(vertical = 7.u),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Row(
            Modifier.weight(1f).clickable(role = Role.Button, onClick = onOpen),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Box(Modifier.width(150.u).height(84.u)) {
                val music = kind == DownloadKind.MUSIC
                val placeholder = if (music) mix(edition.sheet, edition.accent, if (edition.light) .38f else .30f) else edition.field
                val fallbackType = remember(entry.mime, entry.title) { DownloadMedia.formatFileType(entry.mime, entry.title) }
                Cover(
                    key = thumbKey,
                    name = fallbackType,
                    modifier = Modifier.fillMaxSize(),
                    placeholderColor = placeholder,
                    initial = cached,
                    empty = if (music) {
                        {
                            GlyphMark(
                                Glyph.NOTE,
                                if (edition.light) edition.link else edition.accent,
                                Modifier.size(34.u),
                            )
                        }
                    } else null,
                    load = {
                        if (cached != null) cached else DownloadThumbs.load(context, uri, entry.mime, thumbSide)
                    },
                )
                if (badge.isNotEmpty()) {
                    Box(
                        Modifier.align(Alignment.BottomEnd)
                            .padding(4.u)
                            .background(BADGE_BG)
                            .padding(horizontal = 5.u, vertical = 2.u),
                    ) {
                        Label(badge, size = 11.5f, color = BADGE_INK, strong = true)
                    }
                }
            }
            Spacer(Modifier.width(12.u))
            Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(2.u)) {
                Label(title, size = 15.5f, strong = true, lines = 2)
                if (kind == DownloadKind.MUSIC && entry.artist.isNotEmpty()) {
                    Label(entry.artist, size = 13.5f, color = edition.link, lines = 1)
                }
                if (meta.isNotEmpty()) {
                    Label(meta, size = 13f, color = edition.muted, lines = 1)
                }
            }
        }
        GlyphButton(Glyph.MORE_VERT, Modifier.size(38.u, 44.u), onClick = onMenu)
    }
}

@Composable
private fun EntryMenu(
    entry: History.Entry,
    onShare: () -> Unit,
    onRemove: () -> Unit,
    onDismiss: () -> Unit,
) {
    val edition = LocalEdition.current
    BackHandler(onBack = onDismiss)
    Box(
        Modifier.fillMaxSize()
            .background(Color.Black.copy(alpha = 0.48f))
            .clickable(remember { MutableInteractionSource() }, null, onClick = onDismiss),
    ) {
        Column(
            Modifier.align(Alignment.BottomCenter)
                .fillMaxWidth()
                .padding(horizontal = MARGIN.u)
                .padding(bottom = bottomSpace())
                .plate(edition.sheet, edition.line, weight = 1.6f)
                .clickable(remember { MutableInteractionSource() }, null) {}
                .padding(18.u),
        ) {
            Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                Label(DownloadMedia.cleanTitle(entry.title), Modifier.weight(1f), size = 16f, strong = true, lines = 2)
                GlyphButton(Glyph.CLOSE, onClick = onDismiss)
            }
            Spacer(Modifier.height(10.u))
            PlateButton("Compartir", Modifier.fillMaxWidth().height(46.u), main = true, size = 16, onClick = onShare)
            Spacer(Modifier.height(10.u))
            PlateButton("Quitar de la lista", Modifier.fillMaxWidth().height(46.u), size = 16, onClick = onRemove)
            Spacer(Modifier.height(8.u))
            Label("No borra el archivo del celular.", size = 13f, color = edition.muted)
        }
    }
}
