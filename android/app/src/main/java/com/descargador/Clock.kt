package com.descargador

import android.animation.ValueAnimator
import android.os.SystemClock
import android.view.Choreographer
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableLongStateOf
import androidx.compose.runtime.setValue
import androidx.compose.runtime.snapshots.Snapshot

/**
 * The only clock of everything that moves, so all of it is drawn in the same frames: 20 per second. It
 * rests when nobody has touched the screen for a while, and then the app uses no processor.
 */
object Clock : Choreographer.FrameCallback {
    private const val STEP = 42L // up to the next frame of the screen it makes 50
    private const val REST = 11_000L // the system frees the graphics that were not used in 10 seconds, if something is drawn

    /** Milliseconds; zero at rest, so the characters stop in their first pose. */
    var time by mutableLongStateOf(0)
        private set
    private var going = false
    private var waiting = 0
    private var until = 0L

    /** Someone is using the app. */
    fun wake() {
        until = SystemClock.uptimeMillis() + REST
        go()
    }

    private fun go() {
        if (going || !ValueAnimator.areAnimatorsEnabled()) return // some people turn them off in the phone
        going = true
        Choreographer.getInstance().postFrameCallbackDelayed(this, STEP)
    }

    override fun doFrame(nanos: Long) {
        going = false
        if (!Rest.seen) return // the next screen wakes it up
        val rest = waiting == 0 && SystemClock.uptimeMillis() > until
        time = if (rest) 0 else nanos / 1_000_000
        Snapshot.sendApplyNotifications() // drawn in this frame and not in the next one
        if (!rest) go()
    }

    /** Keeps it going without touches while something with an unknown end is on the screen. */
    @Composable
    fun Hold() = DisposableEffect(Unit) {
        waiting++
        go()
        onDispose { waiting-- }
    }
}
