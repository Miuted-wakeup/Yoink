package com.descargador

import android.app.PictureInPictureParams
import android.content.Context
import android.content.Intent
import android.content.pm.ActivityInfo
import android.content.pm.PackageManager
import android.content.res.Configuration
import android.content.res.Resources
import android.graphics.Color
import android.media.AudioManager
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.provider.Settings.System
import android.util.Rational
import android.view.WindowManager.LayoutParams
import androidx.activity.ComponentActivity
import androidx.activity.SystemBarStyle
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.unit.IntSize
import androidx.core.view.WindowCompat
import androidx.core.view.WindowInsetsCompat
import androidx.core.view.WindowInsetsControllerCompat
import kotlin.math.sqrt

/** Window of the player: what it opens, its shape, its brightness and the small one. See [PlayerScreen]. */
class PlayerActivity : ComponentActivity() {
    private val player by lazy { Player(this) }
    private var turned = false // by hand, so the next video does not change it
    private var place = -1 // where it was when nobody saw it any more

    /** Seen as a small window over other apps. */
    var small by mutableStateOf(false)
        private set
    private var grown = false // the small window is gone: now it comes to the front, unless it was closed
    var allowDownload = true
        private set
    var previewAnalysis: Analysis? = null
        private set

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        current?.finish() // only one at a time: the other one may be in a small window
        current = this
        volumeControlStream = AudioManager.STREAM_MUSIC
        val clear = Color.TRANSPARENT
        enableEdgeToEdge(SystemBarStyle.dark(clear), SystemBarStyle.dark(clear))
        window.attributes = window.attributes.apply {
            layoutInDisplayCutoutMode =
                if (Build.VERSION.SDK_INT >= 30) LayoutParams.LAYOUT_IN_DISPLAY_CUTOUT_MODE_ALWAYS else LayoutParams.LAYOUT_IN_DISPLAY_CUTOUT_MODE_SHORT_EDGES
        }
        hideBars()
        Places.load(this)
        allowDownload = intent.getBooleanExtra(DOWNLOAD, true)
        previewAnalysis = if (intent.getBooleanExtra(PREVIEW, false)) previewOf else null
        val clip = savedInstanceState?.getString(FILE)?.let(::saved) ?: read(intent) ?: return finish()
        place = savedInstanceState?.getInt(PLACE, -1) ?: -1
        choose(clip)
        setContent { EditionTheme(edition(Settings.edition), turns = true) { PlayerScreen(player, this) } }
    }

    private fun hideBars() = WindowCompat.getInsetsController(window, window.decorView).run {
        systemBarsBehavior = WindowInsetsControllerCompat.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE
        hide(WindowInsetsCompat.Type.systemBars())
    }

    /** Some phones show the bars again after a menu or another window. */
    override fun onWindowFocusChanged(hasFocus: Boolean) {
        super.onWindowFocusChanged(hasFocus)
        if (hasFocus) hideBars()
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        setIntent(intent)
        allowDownload = intent.getBooleanExtra(DOWNLOAD, true)
        previewAnalysis = if (intent.getBooleanExtra(PREVIEW, false)) previewOf else null
        read(intent)?.let {
            choose(it)
            player.open(it)
        }
    }

    private fun saved(uri: String) = files().firstOrNull { it.uri.toString() == uri }

    /** What was asked for; null for a preview whose link is not in memory any more. */
    private fun read(intent: Intent): Clip? {
        if (intent.getBooleanExtra(PREVIEW, false)) return preview
        val uri = intent.data ?: return null
        val mime = intent.type ?: return null
        return saved(uri.toString()) ?: Clip.kind(mime)?.let { Clip(intent.getStringExtra(TITLE).orEmpty(), uri, mime, it) }
    }

    private fun files() = History.present.mapNotNull { Clip.of(it) }

    private lateinit var chosen: Clip

    private fun choose(clip: Clip) {
        chosen = clip
        player.list = if (clip.preview) emptyList() else files()
        // The gallery already knows its shape, so the window does not turn after it opens.
        fit(clip, if (clip.preview || clip.kind == "audio") IntSize.Zero else Gallery.shape(this, clip.uri))
    }

    // --- Only while it is seen ---

    override fun onStart() {
        super.onStart()
        val clip = player.clip ?: chosen
        // The first time it plays; if the user comes back, it waits where it was.
        if (place < 0) player.open(clip) else player.open(clip, place, go = false)
    }

    override fun onResume() {
        super.onResume()
        grown = false
    }

    override fun onStop() {
        super.onStop()
        if (isChangingConfigurations) return
        player.look()
        place = if (player.ended) 0 else player.position
        player.close()
        if (small || grown) finish() // the small window was closed
    }

    override fun onSaveInstanceState(outState: Bundle) {
        super.onSaveInstanceState(outState)
        val clip = player.clip?.takeIf { !it.preview } ?: return
        player.look()
        outState.putString(FILE, clip.uri.toString())
        outState.putInt(PLACE, if (player.ended) 0 else player.position)
    }

    override fun onDestroy() {
        super.onDestroy()
        if (current === this) current = null
        player.release()
        if (isFinishing && (preview === player.clip || (::chosen.isInitialized && preview === chosen))) {
            preview = null
            previewOf = null
        } // the next one may be waiting for its own
    }

    override fun onUserInteraction() {
        if (player.clip?.kind == "audio") Clock.wake() // the character is on the screen
    }

    // --- Shape ---

    private val lying get() = resources.configuration.orientation == Configuration.ORIENTATION_LANDSCAPE

    /** Wide videos are seen lying down and the others upright, until somebody turns the screen by hand. */
    fun fit(clip: Clip, shape: IntSize) {
        if (clip.kind == "audio") requestedOrientation = ActivityInfo.SCREEN_ORIENTATION_SENSOR_PORTRAIT
        else if (!turned && !small && shape != IntSize.Zero) requestedOrientation =
            if (shape.width > shape.height) ActivityInfo.SCREEN_ORIENTATION_SENSOR_LANDSCAPE else ActivityInfo.SCREEN_ORIENTATION_SENSOR_PORTRAIT
    }

    fun turn() {
        turned = true
        requestedOrientation = if (lying) ActivityInfo.SCREEN_ORIENTATION_SENSOR_PORTRAIT else ActivityInfo.SCREEN_ORIENTATION_SENSOR_LANDSCAPE
    }

    val shrinks by lazy { packageManager.hasSystemFeature(PackageManager.FEATURE_PICTURE_IN_PICTURE) }

    /** Leaves the video in a small window over the other apps. */
    fun shrink() {
        val shape = player.shape.takeIf { it != IntSize.Zero } ?: return
        // The system only takes shapes between these two.
        val ratio = (shape.width.toFloat() / shape.height).coerceIn(.42f, 2.38f)
        val params = PictureInPictureParams.Builder().setAspectRatio(Rational((ratio * 1000).toInt(), 1000)).build()
        if (!runCatching { enterPictureInPictureMode(params) }.getOrDefault(false)) toast("Tu celular no permite la ventana pequeña para Yoink.")
    }

    override fun onPictureInPictureModeChanged(isInPictureInPictureMode: Boolean, newConfig: Configuration) {
        super.onPictureInPictureModeChanged(isInPictureInPictureMode, newConfig)
        grown = small && !isInPictureInPictureMode
        small = isInPictureInPictureMode
    }

    // --- Brightness ---

    /**
     * From 0 to 1, as the eye sees it: with the real light, half of the way would already look like all of it. It is only
     * of this window, so the phone goes back to its own when it closes.
     */
    var brightness: Float
        get() = sqrt(window.attributes.screenBrightness.takeIf { it >= 0 } ?: usual())
        set(value) {
            window.attributes = window.attributes.apply { screenBrightness = (value * value).coerceIn(.002f, 1f) }
        }

    /** The one of the phone. Some use a scale that is not the usual one of 255. */
    private fun usual(): Float {
        val id = Resources.getSystem().getIdentifier("config_screenBrightnessSettingMaximum", "integer", "android")
        val most = runCatching { resources.getInteger(id) }.getOrDefault(255).coerceAtLeast(255)
        return (System.getInt(contentResolver, System.SCREEN_BRIGHTNESS, most / 2).toFloat() / most).coerceIn(0f, 1f)
    }

    companion object {
        private const val TITLE = "title"
        private const val PREVIEW = "preview"
        private const val DOWNLOAD = "download"
        private const val FILE = "file"
        private const val PLACE = "place"

        private var current: PlayerActivity? = null

        /** What a link has. It stays here and not in the intent because its headers can carry a session. */
        private var preview: Clip? = null
        private var previewOf: Analysis? = null

        fun intent(context: Context, uri: Uri, mime: String, title: String): Intent =
            Intent(context, PlayerActivity::class.java).setDataAndType(uri, mime).putExtra(TITLE, title)

        fun show(context: Context, clip: Clip, allowDownload: Boolean = true, analysis: Analysis? = null) {
            preview = clip
            previewOf = analysis
            context.startActivity(
                Intent(context, PlayerActivity::class.java)
                    .putExtra(PREVIEW, true)
                    .putExtra(DOWNLOAD, allowDownload)
            )
        }
    }
}
