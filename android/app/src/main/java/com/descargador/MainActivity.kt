package com.descargador

import android.Manifest
import android.content.ClipboardManager
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.graphics.Color
import android.os.Build
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.SystemBarStyle
import androidx.activity.compose.BackHandler
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.Crossfade
import androidx.compose.animation.core.tween
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.slideInVertically
import androidx.compose.animation.slideOutVertically
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import kotlin.concurrent.thread

enum class Overlay { NONE, SETTINGS, DOWNLOADS, PICTURE }

/** Open panel of the main screen; the console also opens them. */
object Overlays {
    var current by mutableStateOf(Overlay.NONE)
}

class MainActivity : ComponentActivity() {
    private val askNotifications = registerForActivityResult(ActivityResultContracts.RequestPermission()) {}
    private var pendingPreset: String? = null

    override fun onCreate(savedInstanceState: Bundle?) {
        setTheme(resources.getIdentifier("App_${edition(Settings.edition).key}", "style", packageName))
        super.onCreate(savedInstanceState)
        paintBars(edition(Settings.edition))
        thread { Identity.publishShortcuts(this, (EDITIONS.firstOrNull { Identity.isCurrent(this, it.key) } ?: EDITIONS.first()).key) }
        if (savedInstanceState == null) {
            Notice.onLaunch(this)
            readShortcut(intent)
        } else {
            greeted = true
            savedInstanceState.getString(PANEL)?.let { Overlays.current = Overlay.valueOf(it) }
        }
        setContent {
            val edition = edition(Settings.edition)
            Box(Modifier.fillMaxSize()) {
                Crossfade(edition, animationSpec = tween(350), label = "edition") { shown ->
                    EditionTheme(shown) {
                        if (shown.console) ConsoleScreen(::select) else HomeScreen(::select)
                    }
                }
                EditionTheme(edition) {
                    if (greeted) Notice.Overlay()
                    for (overlay in listOf(Overlay.SETTINGS, Overlay.DOWNLOADS, Overlay.PICTURE)) {
                        AnimatedVisibility(
                            Overlays.current == overlay,
                            enter = fadeIn(tween(160)) + slideInVertically(tween(260)) { it / 3 },
                            exit = fadeOut(tween(160)) + slideOutVertically(tween(220)) { it / 3 },
                        ) {
                            BackHandler { Overlays.current = Overlay.NONE }
                            when (overlay) {
                                Overlay.SETTINGS -> SettingsPanel()
                                Overlay.DOWNLOADS -> DownloadsPanel()
                                else -> PicturePanel()
                            }
                        }
                    }
                    if (!greeted) Splash {
                        greeted = true
                        askForNotifications()
                    }
                }
            }
        }
    }

    override fun onSaveInstanceState(outState: Bundle) {
        super.onSaveInstanceState(outState)
        outState.putString(PANEL, Overlays.current.name)
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        readShortcut(intent)
    }

    private fun readShortcut(intent: Intent) {
        when (intent.action) {
            ACTION_PASTE -> pendingPreset = intent.getStringExtra(PRESET)
            ACTION_DOWNLOADS -> if (Settings.edition == "lain") Console.run(this, "carpeta") else Overlays.current = Overlay.DOWNLOADS
        }
    }

    /** The clipboard can only be read while the window has the focus. */
    override fun onWindowFocusChanged(hasFocus: Boolean) {
        super.onWindowFocusChanged(hasFocus)
        val preset = pendingPreset ?: return
        if (!hasFocus) return
        pendingPreset = null
        val link = copiedText(this)?.let(::findLinks)?.firstOrNull()
        if (link == null) toast("No hay ningún link copiado.")
        else if (preset == "ask") Finder.search(link)
        else Downloads.add(this, Job(link, preset))
    }

    /** Files can be deleted in the gallery while the app is not in front. */
    override fun onStart() {
        super.onStart()
        Clock.wake()
        DownloadWidget.refresh(this)
        Updates.lookSoon(this)
    }

    override fun onUserInteraction() = Clock.wake()

    override fun onStop() {
        super.onStop()
        if (!isChangingConfigurations) Notice.onBackground()
    }

    private fun select(edition: Edition) {
        Settings.edition = edition.key
        paintBars(edition)
        DownloadWidget.refresh(this)
    }

    private fun paintBars(edition: Edition) {
        val clear = Color.TRANSPARENT
        enableEdgeToEdge(
            SystemBarStyle.dark(clear),
            if (edition.light) SystemBarStyle.light(clear, clear) else SystemBarStyle.dark(clear),
        )
        if (Build.VERSION.SDK_INT >= 31) {
            splashScreen.setSplashScreenTheme(resources.getIdentifier("App_${edition.key}", "style", packageName))
        }
    }

    private fun askForNotifications() {
        if (Build.VERSION.SDK_INT >= 33 &&
            checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED
        ) askNotifications.launch(Manifest.permission.POST_NOTIFICATIONS)
    }

    companion object {
        const val ACTION_PASTE = "com.descargador.PASTE"
        const val ACTION_DOWNLOADS = "com.descargador.DOWNLOADS"
        const val PRESET = "preset"
        private const val PANEL = "panel"

        /** The loading screen is shown when the app is opened, not when the user comes back to it. */
        private var greeted by mutableStateOf(false)
    }
}

fun copiedText(context: Context): String? = runCatching {
    context.getSystemService(ClipboardManager::class.java).primaryClip?.getItemAt(0)?.coerceToText(context)?.toString()
}.getOrNull()

fun Context.toast(text: String) = android.widget.Toast.makeText(this, text, android.widget.Toast.LENGTH_LONG).show()
