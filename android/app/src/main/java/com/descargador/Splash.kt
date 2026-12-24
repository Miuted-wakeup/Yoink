package com.descargador

import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.FastOutSlowInEasing
import androidx.compose.animation.core.tween
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.size
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.CompositingStrategy
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.input.pointer.pointerInput
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

/** Without a layer of its own, which would keep 13 MB of graphics memory for the whole screen. */
private fun Modifier.fade(value: () -> Float) = graphicsLayer {
    alpha = value()
    compositingStrategy = CompositingStrategy.ModulateAlpha
}

/** Loading screen: an object of the series fades in and out while the engine starts. */
@Composable
fun Splash(onDone: () -> Unit) {
    val edition = LocalEdition.current
    val image = picture("splash_${edition.key}.webp")
    val show = remember { Animatable(0f) }
    val move = remember { Animatable(0f) }
    val cover = remember { Animatable(1f) }
    LaunchedEffect(image != null) {
        if (image == null) return@LaunchedEffect
        launch { move.animateTo(1f, tween(1250, easing = FastOutSlowInEasing)) }
        show.animateTo(1f, tween(400))
        delay(450)
        show.animateTo(0f, tween(320))
        cover.animateTo(0f, tween(260))
        onDone()
    }
    Box(
        Modifier.fillMaxSize().fade { cover.value }.background(edition.sheet)
            .pointerInput(Unit) {}, // nothing behind can be pressed meanwhile
        Alignment.Center,
    ) {
        Column(Modifier.fade { show.value }, horizontalAlignment = Alignment.CenterHorizontally) {
            Box(
                Modifier.size(400.u).graphicsLayer {
                    val size = .9f + .12f * move.value
                    scaleX = size
                    scaleY = size
                    when (edition.key) {
                        "rias" -> rotationZ = 40 * move.value
                        "riyo", "schooldays" -> rotationZ = -5 + 5 * move.value
                    }
                },
                Alignment.Center,
            ) {
                if (edition.console) {
                    Sprite("glitch_lain.webp", 24, Modifier.size(300.u, 325.u), 90, true, 6)
                    Box(Modifier.size(300.u, 325.u).scanlines(LocalUnit.current))
                } else Art("splash_${edition.key}.webp", Modifier.fillMaxSize())
            }
            Spacer(Modifier.height(14.u))
            Label(
                if (edition.console) "present day, present time" else "Yoink by Muted",
                size = 18, color = edition.link, head = true,
            )
        }
    }
}
