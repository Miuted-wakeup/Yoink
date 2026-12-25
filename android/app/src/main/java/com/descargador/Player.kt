package com.descargador

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.media.AudioAttributes
import android.media.AudioFocusRequest
import android.media.AudioManager
import android.media.MediaMetadata
import android.media.MediaPlayer
import android.media.PlaybackParams
import android.media.session.MediaSession
import android.media.session.PlaybackState
import android.net.Uri
import android.view.Surface
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.unit.IntSize
import org.json.JSONObject
import java.io.FileNotFoundException
import kotlin.concurrent.thread

/**
 * What the player opens: a download or, with the [link] that has it and its [site], something that is not downloaded
 * yet. [kind] is "video", "audio" or "loop", a GIF that came as a video.
 */
class Clip(
    val title: String, val uri: Uri, val mime: String, val kind: String,
    val headers: Map<String, String> = emptyMap(), val link: String = "", val site: String = "",
) {
    val preview get() = link.isNotEmpty()

    companion object {
        /** The kind of a file, or null if it is not for the player. */
        fun kind(mime: String) = mime.substringBefore('/').takeIf { it == "video" || it == "audio" }

        fun of(entry: History.Entry) = kind(entry.mime)?.let { Clip(entry.title.substringBeforeLast('.'), Uri.parse(entry.uri), entry.mime, it) }
    }
}

enum class Repeat { NONE, ONE, ALL }

/** Second where each long video was left, the last one first. */
object Places : StoredList<Places.Entry>(
    "places.json", 60, { Entry(it.getString("uri"), it.getInt("at")) }, { JSONObject().put("uri", it.uri).put("at", it.at) },
) {
    data class Entry(val uri: String, val at: Int)

    private const val LONG = 120_000 // shorter ones always start from the beginning
    private const val EDGE = 10_000

    fun of(clip: Clip) = entries.firstOrNull { it.uri == clip.uri.toString() }?.at ?: 0

    fun keep(clip: Clip, at: Int, duration: Int) {
        val uri = clip.uri.toString()
        drop { it.uri == uri }
        if (duration >= LONG && at in EDGE..duration - EDGE) put(listOf(Entry(uri, at)))
    }
}

/**
 * The player of the system, with what a screen has to show of it. It adds nothing to the size of the app, and it only
 * exists between [open] and [close]: on pause nothing works, and closed it takes nothing.
 *
 * Everything here happens on the main thread.
 */
class Player(context: Context) {
    private val app = context.applicationContext
    private val sound = app.getSystemService(AudioManager::class.java)
    private var engine: MediaPlayer? = null
    private var ready = false
    private var held = false // stopped only while the finger chooses another moment

    /** It plays as soon as it can: after getting ready, or when the call that stopped it ends. */
    private var wanted = false

    /** What can be opened with [step], in the order of the list of downloads. */
    var list = emptyList<Clip>()
    var clip by mutableStateOf<Clip?>(null)
        private set
    var playing by mutableStateOf(false)
        private set
    var loading by mutableStateOf(false)
        private set
    var ended by mutableStateOf(false)
        private set

    /** Why it cannot be played; empty if it can. */
    var problem by mutableStateOf("")
        private set

    /** Milliseconds, or 0 if it is not known, as in a live video. */
    var duration by mutableIntStateOf(0)
        private set

    /** It only changes with [look], so nothing is drawn again while nobody sees the time. */
    var position by mutableIntStateOf(0)
        private set
    var shape by mutableStateOf(IntSize.Zero)
        private set
    var speed by mutableFloatStateOf(1f)
        private set

    /** Twice as fast while the finger is held. */
    var hurried by mutableStateOf(false)
        private set
    var repeat by mutableStateOf(Repeat.NONE)
        private set

    /** Second where a long video went on because it was left there; 0 if it started from the beginning. */
    var resumed by mutableIntStateOf(0)
        private set

    /** Where the video is painted. It waits for it: otherwise the sound would start alone and go back. */
    var surface: Surface? = null
        set(value) {
            field = value
            runCatching { engine?.setSurface(value) }
            if (value != null && ready && wanted && !playing && !ended) play()
        }

    // --- What to play ---

    /** Opens [next] at [start]; with [go] it plays as soon as it is ready. */
    fun open(next: Clip, start: Int = Places.of(next), go: Boolean = true) {
        close()
        clip = next
        problem = ""
        ended = false
        loading = true
        duration = 0
        position = start
        resumed = if (go) start else 0
        shape = IntSize.Zero
        wanted = go
        val player = MediaPlayer().also { engine = it }
        player.setAudioAttributes(ATTRIBUTES)
        player.setOnVideoSizeChangedListener { _, width, height -> if (width > 0 && height > 0) shape = IntSize(width, height) }
        player.setOnPreparedListener { begin(it) }
        player.setOnInfoListener { _, what, _ ->
            when (what) {
                MediaPlayer.MEDIA_INFO_BUFFERING_START -> loading = true
                MediaPlayer.MEDIA_INFO_BUFFERING_END, MediaPlayer.MEDIA_INFO_VIDEO_RENDERING_START -> loading = false
            }
            false
        }
        player.setOnCompletionListener { finish() }
        player.setOnErrorListener { _, what, extra ->
            Journal.write(app, "player: error $what, $extra (${next.kind}${if (next.preview) ", preview" else ""})")
            fail(if (next.preview) "Este sitio no deja verlo antes de descargarlo." else "El celular no pudo abrir este archivo.")
            true
        }
        try {
            if (next.preview) player.setDataSource(app, next.uri, next.headers)
            else (app.contentResolver.openAssetFileDescriptor(next.uri, "r") ?: throw FileNotFoundException()).use { player.setDataSource(it) }
            surface?.let(player::setSurface)
            player.prepareAsync()
        } catch (error: Exception) {
            Journal.write(app, "player: $error")
            val gone = error is FileNotFoundException || error is SecurityException
            if (gone) History.remove(next.uri.toString())
            fail(if (gone) "Ese archivo ya no está en el celular." else "No se pudo abrir.")
        }
        tell()
    }

    private fun begin(player: MediaPlayer) {
        val clip = clip ?: return
        ready = true
        loading = false
        duration = player.duration.coerceAtLeast(0)
        if (clip.kind == "loop") player.setVolume(0f, 0f)
        player.isLooping = clip.kind == "loop" || repeat == Repeat.ONE
        // It also shows the picture of that moment if it is going to stay on pause.
        if (position > 0 || !wanted) player.seekTo(position.toLong(), MediaPlayer.SEEK_CLOSEST)
        if (wanted && (surface != null || clip.kind == "audio")) play()
        tell()
    }

    private fun fail(reason: String) {
        close(keep = false)
        problem = reason
    }

    private fun finish() {
        if (repeat == Repeat.ALL && list.size > 1) return step(1)
        position = duration
        if (repeat == Repeat.ALL) return restart()
        ended = true
        playing = false
        rest()
        tell()
    }

    /** Nobody wanted to start again: the notice leaves. */
    fun forget() {
        resumed = 0
    }

    fun restart() {
        seek(0)
        play()
    }

    /** Whether there is something [by] places further in the list; it goes round if everything is repeated. */
    fun has(by: Int) = list.size > 1 && (repeat == Repeat.ALL || place + by in list.indices)

    private val place get() = list.indexOfFirst { it.uri == clip?.uri }

    /** The next one, or the one before. Going back in the middle of a video starts it again. */
    fun step(by: Int) {
        look()
        if (by < 0 && position > 4000 || !has(by)) return restart()
        open(list[(place + by).mod(list.size)])
    }

    /** Lets the player go, with its decoders; it remembers the second of the long videos. */
    fun close(keep: Boolean = true) {
        val old = engine ?: return
        look()
        clip?.let { if (keep && ready && !it.preview) Places.keep(it, if (ended) 0 else position, duration) }
        engine = null
        ready = false
        playing = false
        loading = false
        hurried = false
        held = false
        rest()
        old.setOnPreparedListener(null)
        old.setOnInfoListener(null)
        old.setOnCompletionListener(null)
        old.setOnErrorListener(null)
        old.setOnVideoSizeChangedListener(null)
        runCatching { old.setSurface(null) } // the next one needs it now, and the rest can take a while
        thread(name = "player") { old.release() }
    }

    /** After this it cannot be used again. */
    fun release() {
        close()
        session.release()
    }

    // --- Controls ---

    fun toggle() = if (playing) pause() else play()

    fun play() {
        wanted = true
        val player = engine
        if (player == null || !ready) return
        if (clip?.kind != "loop" && sound.requestAudioFocus(focus) != AudioManager.AUDIOFOCUS_REQUEST_GRANTED) return
        if (ended) position = 0
        ended = false
        player.start()
        playing = true
        if (speed != 1f || hurried) pace()
        if (!listening) {
            listening = true
            app.registerReceiver(unplugged, IntentFilter(AudioManager.ACTION_AUDIO_BECOMING_NOISY))
        }
        tell()
    }

    fun pause() {
        wanted = false
        stop()
        rest()
    }

    private fun stop() {
        if (!playing) return
        look()
        runCatching { engine?.pause() }
        playing = false
        hurried = false
        tell()
    }

    /** The phone can play something else, and nobody has to say that the headphones were taken out. */
    private fun rest() {
        sound.abandonAudioFocusRequest(focus)
        if (listening) app.unregisterReceiver(unplugged)
        listening = false
    }

    /** Reads the second where it is. */
    fun look() {
        if (ready && !held && !ended) engine?.let { position = it.currentPosition }
    }

    /** Goes to a moment. Without [exact] it shows the nearest whole picture, which is faster. */
    fun seek(to: Int, exact: Boolean = true) {
        if (!ready || duration == 0) return
        position = to.coerceIn(0, duration)
        ended = false
        resumed = 0
        engine?.seekTo(position.toLong(), if (exact) MediaPlayer.SEEK_CLOSEST else MediaPlayer.SEEK_CLOSEST_SYNC)
        if (exact) tell()
    }

    /** The finger is choosing a moment: it waits, and a file of the phone shows each one. */
    fun drag(to: Int) {
        if (!ready || duration == 0) return
        if (!held) {
            held = true
            if (playing) engine?.pause()
        }
        if (clip?.preview == true) position = to.coerceIn(0, duration) else seek(to, exact = false)
    }

    /** The finger left: it goes on from the chosen moment. */
    fun drop() {
        if (!held) return
        held = false
        seek(position)
        if (playing) {
            engine?.start()
            if (speed != 1f) pace()
        }
    }

    fun pace(to: Float) {
        speed = to
        if (playing) pace()
        tell()
    }

    fun hurry(on: Boolean) {
        if (hurried == on || on && !playing) return
        hurried = on
        if (playing) pace()
    }

    /** On pause the system would start to play, so it is only called while it does. */
    private fun pace() {
        runCatching { engine?.playbackParams = PlaybackParams().allowDefaults().setPitch(1f).setSpeed(if (hurried) 2f else speed) }
    }

    fun repeat(how: Repeat) {
        repeat = how
        if (ready && clip?.kind != "loop") engine?.isLooping = how == Repeat.ONE
    }

    // --- The rest of the phone ---

    private val focus = AudioFocusRequest.Builder(AudioManager.AUDIOFOCUS_GAIN).setAudioAttributes(ATTRIBUTES)
        .setOnAudioFocusChangeListener { change ->
            when (change) {
                AudioManager.AUDIOFOCUS_LOSS -> pause()
                AudioManager.AUDIOFOCUS_LOSS_TRANSIENT -> stop() // a call: it goes on when it ends
                AudioManager.AUDIOFOCUS_GAIN -> if (wanted && !playing && !ended) play()
            }
        }.build()

    private var listening = false
    private val unplugged = object : BroadcastReceiver() {
        override fun onReceive(context: Context, intent: Intent) = pause()
    }

    /** The buttons of the headphones and of the small window. */
    private val session = MediaSession(app, "yoink").apply {
        setCallback(object : MediaSession.Callback() {
            override fun onPlay() = play()
            override fun onPause() = pause()
            override fun onStop() = pause()
            override fun onSeekTo(at: Long) = seek(at.toInt())
            override fun onSkipToNext() = if (has(1)) step(1) else Unit
            override fun onSkipToPrevious() = step(-1)
            override fun onFastForward() = jump(10)
            override fun onRewind() = jump(-10)
        })
        isActive = true
    }

    fun jump(seconds: Int) {
        look()
        seek(position + seconds * 1000)
    }

    private fun tell() {
        val clip = clip ?: return
        val state = if (playing) PlaybackState.STATE_PLAYING else if (loading) PlaybackState.STATE_BUFFERING else PlaybackState.STATE_PAUSED
        var actions = PlaybackState.ACTION_PLAY or PlaybackState.ACTION_PAUSE or PlaybackState.ACTION_PLAY_PAUSE or PlaybackState.ACTION_SEEK_TO
        if (has(1)) actions = actions or PlaybackState.ACTION_SKIP_TO_NEXT
        if (has(-1)) actions = actions or PlaybackState.ACTION_SKIP_TO_PREVIOUS
        session.setPlaybackState(PlaybackState.Builder().setActions(actions).setState(state, position.toLong(), if (playing) speed else 0f).build())
        session.setMetadata(
            MediaMetadata.Builder().putString(MediaMetadata.METADATA_KEY_TITLE, clip.title)
                .putLong(MediaMetadata.METADATA_KEY_DURATION, if (duration > 0) duration.toLong() else -1).build(),
        )
    }

    private companion object {
        val ATTRIBUTES: AudioAttributes = AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_MEDIA)
            .setContentType(AudioAttributes.CONTENT_TYPE_MOVIE).build()
    }
}

/** "1:34", or "1:02:07" from one hour on. */
fun clock(milliseconds: Int): String {
    val seconds = milliseconds / 1000
    val rest = "%02d".format(java.util.Locale.US, seconds % 60)
    return if (seconds < 3600) "${seconds / 60}:$rest" else "${seconds / 3600}:%02d:$rest".format(java.util.Locale.US, seconds / 60 % 60)
}
