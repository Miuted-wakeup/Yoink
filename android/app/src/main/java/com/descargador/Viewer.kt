package com.descargador

import android.graphics.drawable.AnimatedImageDrawable
import android.graphics.drawable.Drawable
import android.widget.ImageView
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.asPaddingValues
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.navigationBars
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.produceState
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.drawBehind
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.viewinterop.AndroidView
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

/** Thumbnail of [analysis] with the play/expand badge and opening bar when previewable. */
@Composable
internal fun PreviewCover(
    analysis: Analysis,
    opening: Boolean,
    modifier: Modifier,
    fallbackLabel: String = "",
    fallback: (@Composable () -> Unit)? = null,
    load: suspend () -> ImageBitmap?,
    onPreview: () -> Unit,
) {
    val edition = LocalEdition.current
    val unit = LocalUnit.current
    val canPreview = analysis.preview.isNotEmpty()
    val (ready, picture) = produceState<Pair<Boolean, ImageBitmap?>>(false to null, analysis.id) {
        value = false to null
        value = true to withContext(Dispatchers.IO) { load() }
    }.value
    val mascot = ready && picture == null && !canPreview && fallback != null
    val framed = if (edition.console && !mascot) Modifier.border(unit, edition.line).padding(1.u) else Modifier
    val touch = if (canPreview) {
        Modifier.semantics { contentDescription = "Ver antes de descargar" }
            .clickable(true, "Ver antes de descargar", Role.Button, onClick = onPreview)
    } else Modifier
    Box(modifier.then(framed).then(touch), Alignment.Center) {
        if (mascot) {
            fallback()
        } else {
            Box(Modifier.fillMaxSize().background(edition.field), Alignment.Center) {
                if (picture != null) Image(picture, null, Modifier.fillMaxSize(), contentScale = ContentScale.Crop)
                else if (ready && fallbackLabel.isNotEmpty()) Label(fallbackLabel, size = 17, color = edition.muted, head = true)
            }
            if (opening) {
                val bar = if (edition.console) Modifier.background(edition.sheet.copy(alpha = .85f)).padding(horizontal = 6.u, vertical = 4.u) else Modifier
                Box(bar, Alignment.Center) { Progress(-1f, Modifier.width(110.u), 11) }
            } else if (canPreview) {
                GlyphMark(
                    if (analysis.preview in listOf("image", "gif")) Glyph.FILL else Glyph.PLAY, Color.White,
                    Modifier.size(44.u).drawBehind {
                        drawCircle(Color.Black.copy(alpha = .6f))
                        drawCircle(Color.White.copy(alpha = .85f), size.width / 2 * .95f, style = Stroke(size.width * .04f))
                    }.padding(9.u),
                )
            }
        }
    }
}

/** A picture or a GIF, which moves while it is seen. The system draws it, so it does not go through the clock of the app. */
@Composable
fun Still(drawable: Drawable, modifier: Modifier) = AndroidView(
    ::ImageView, modifier,
    onRelease = {
        (it.drawable as? AnimatedImageDrawable)?.stop()
        it.setImageDrawable(null)
    },
) {
    if (it.drawable !== drawable) {
        (it.drawable as? AnimatedImageDrawable)?.stop()
        it.setImageDrawable(drawable)
        (drawable as? AnimatedImageDrawable)?.start()
    }
}

/** The picture or the GIF of a link, whole, before downloading it. */
@Composable
fun PicturePanel(
    found: Analysis? = Finder.analysis,
    allowDownload: Boolean = true,
    onClose: () -> Unit = { Overlays.current = Overlay.NONE },
) {
    val context = LocalContext.current
    val side = context.resources.displayMetrics.run { maxOf(widthPixels, heightPixels) }
    val (ready, drawable) = produceState<Pair<Boolean, Drawable?>>(false to null, found?.id) {
        value = false to null
        value = true to withContext(Dispatchers.IO) { found?.let(Engine::picture)?.let { Pictures.whole(it, side) } }
    }.value
    DisposableEffect(drawable) {
        onDispose { (drawable as? AnimatedImageDrawable)?.stop() }
    }
    Box(
        Modifier.fillMaxSize().background(Color.Black.copy(alpha = .94f))
            .clickable(remember { MutableInteractionSource() }, null, onClick = onClose),
        Alignment.Center,
    ) {
        if (drawable != null) Still(drawable, Modifier.fillMaxSize())
        else if (!ready) Progress(-1f, Modifier.width(230.u))
        else Label("Este sitio no deja verlo antes de descargarlo.", Modifier.padding(horizontal = 40.u), color = OVER, align = TextAlign.Center, lines = 2)
        Row(
            Modifier.align(Alignment.BottomCenter)
                .padding(bottom = WindowInsets.navigationBars.asPaddingValues().calculateBottomPadding() + 22.u).height(50.u),
            Arrangement.spacedBy(12.u),
        ) {
            PlateButton("Cerrar", Modifier.width(120.u).fillMaxHeight(), onClick = onClose)
            if (allowDownload && found != null && !Finder.sent && Finder.chosen.isNotEmpty()) {
                PlateButton("Descargar", Modifier.width(170.u).fillMaxHeight(), true, 17) {
                    Finder.download(context)
                    onClose()
                }
            }
        }
    }
}
