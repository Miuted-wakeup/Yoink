package com.descargador

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier

/** What is asked before a download: first the format and then one of its qualities. */
class Format(val name: String, val options: List<Option>) {
    /** The files of a gallery can be taken one by one; anything else has a single answer. */
    val several = options.any { it.choice.id.startsWith("item-") }

    /** Option that comes marked: the limits of the settings, or the first one. */
    fun usual(found: Analysis): Option {
        val video = found.pick("best", Settings.shareLimit)
        return options.firstOrNull { it.choice == video && it.audio == null }
            ?: options.firstOrNull { it.audio == Settings.audioQuality } ?: options.first()
    }
}

/** [audio] is the bitrate, "0" for the best one; null when the format does not have it. */
data class Option(val choice: Choice, val label: String, val detail: String, val audio: String? = null)

private val LOSSY = setOf("mp3", "m4a", "opus")
private val BITRATES = listOf(
    "0" to "La mejor", "320" to "320 kbps", "256" to "256 kbps", "192" to "192 kbps", "128" to "128 kbps", "96" to "96 kbps",
)
private val ORDER = listOf(
    "MP4", "MKV", "WEBM", "Video", "Original", "MP3", "GIF", "JPG", "PNG", "M4A", "WAV", "FLAC", "OPUS", "Miniatura",
)

/** The options of a link grouped by format, the most used first. */
fun formats(found: Analysis): List<Format> =
    found.choices.groupBy(::formatOf).map { (name, choices) -> Format(name, choices.flatMap(::optionsOf)) }
        .sortedBy { ORDER.indexOf(it.name) }

private fun formatOf(choice: Choice): String = when {
    choice.id == "thumbnail" -> "Miniatura"
    choice.id == "gif" -> "GIF"
    choice.kind == "audio" && choice.target != "original" -> choice.target.uppercase()
    // Only yt-dlp delivers the container of the settings, and its videos also name a quality.
    choice.target == "mp4" -> if (" · " in choice.label) Settings.videoFormat.uppercase() else "MP4"
    choice.target != "original" -> choice.target.uppercase()
    choice.id == "video-best" -> "Video"
    else -> "Original"
}

private fun optionsOf(choice: Choice): List<Option> {
    val details = choice.detail.split(" · ")
    if (choice.kind == "audio" && choice.target in LOSSY) {
        val seconds = details.firstOrNull { ':' in it }.orEmpty().split(':').fold(0L) { sum, part -> sum * 60 + (part.toLongOrNull() ?: 0) }
        return BITRATES.map { (rate, label) ->
            val bytes = seconds * rate.toLong() * 1000 / 8
            Option(choice, label, if (bytes > 0) "~" + formatSize(bytes) else "", rate)
        }
    }
    val quality = choice.label.substringAfter(" · ", "").replaceFirstChar(Char::uppercase)
    return listOf(
        when {
            choice.side > 0 -> Option(choice, quality, details.firstOrNull { it.startsWith("~") }.orEmpty())
            quality.isNotEmpty() -> Option(choice, quality, choice.detail)
            choice.kind == "audio" && choice.target != "original" -> Option(choice, "Sin pérdida", choice.detail)
            else -> Option(choice, choice.label, choice.detail)
        }
    )
}

/** Formats as buttons and, below, the qualities of the chosen one. */
@Composable
fun ColumnScope.Question(formats: List<Format>, format: Format, chosen: List<Option>, onFormat: (Format) -> Unit, onOption: (Option) -> Unit) {
    Section("Formato")
    Spacer(Modifier.height(8.u))
    Column(verticalArrangement = Arrangement.spacedBy(8.u)) {
        formats.chunked(4).forEach { row ->
            Row(Modifier.fillMaxWidth().height(42.u), Arrangement.spacedBy(8.u)) {
                row.forEach { Chip(it.name, it.name == format.name, Modifier.weight(1f).fillMaxHeight(), 15.5f) { onFormat(it) } }
                // The last row keeps the width of the others.
                if (formats.size > 4) repeat(4 - row.size) { Spacer(Modifier.weight(1f)) }
            }
        }
    }
    Spacer(Modifier.height(14.u))
    Section(if (format.several) "Archivos" else "Calidad")
    Spacer(Modifier.height(4.u))
    LazyColumn(Modifier.weight(1f)) {
        items(format.options, key = { "${it.choice.id} ${it.audio}" }) { option ->
            OptionRow(option.label, option.detail, option in chosen) { onOption(option) }
        }
    }
}
