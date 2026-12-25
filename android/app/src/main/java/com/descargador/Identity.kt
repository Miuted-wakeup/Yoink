package com.descargador

import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.content.pm.ShortcutInfo
import android.content.pm.ShortcutManager
import android.graphics.drawable.Icon

/**
 * Icon of the app and entries of the share menu. Android fixes them in the manifest, so there is
 * one alias for each edition and only the one in use is enabled.
 */
object Identity {
    private const val SHARE = "com.descargador.category.SHARE"
    val SHORTCUTS = listOf(
        Triple("best", "Video o imagen", "VER"), Triple("mp3", "Solo MP3", "MP3"), Triple("ask", "Elegir formato", "• • •"),
    )

    private fun launcher(context: Context, key: String) = ComponentName(context, "com.descargador.Launcher_$key")

    private fun share(context: Context, key: String) = ComponentName(context, "com.descargador.Share_$key")

    fun isCurrent(context: Context, key: String): Boolean {
        val state = context.packageManager.getComponentEnabledSetting(launcher(context, key))
        return state == PackageManager.COMPONENT_ENABLED_STATE_ENABLED ||
            (state == PackageManager.COMPONENT_ENABLED_STATE_DEFAULT && key == EDITIONS.first().key)
    }

    /** Called when the app leaves the screen: some launchers restart it when its icon changes. */
    fun apply(context: Context, key: String) {
        if (isCurrent(context, key)) return
        val manager = context.packageManager
        fun set(component: ComponentName, enabled: Boolean) = manager.setComponentEnabledSetting(
            component,
            if (enabled) PackageManager.COMPONENT_ENABLED_STATE_ENABLED else PackageManager.COMPONENT_ENABLED_STATE_DISABLED,
            PackageManager.DONT_KILL_APP,
        )
        // The new one goes first, so the app never disappears from the launcher.
        set(launcher(context, key), true)
        set(share(context, key), true)
        EDITIONS.filter { it.key != key }.forEach {
            set(launcher(context, it.key), false)
            set(share(context, it.key), false)
        }
        publishShortcuts(context, key)
    }

    /** Direct targets of the share menu; they also appear when the icon is held. */
    fun publishShortcuts(context: Context, key: String) {
        val edition = edition(key)
        val stamp = "$key ${BuildConfig.VERSION_NAME}"
        if (Settings.shortcuts == stamp) return // the system keeps them
        runCatching {
            context.getSystemService(ShortcutManager::class.java).dynamicShortcuts = SHORTCUTS.mapIndexed { rank, (id, label, badge) ->
                ShortcutInfo.Builder(context, id)
                    .setActivity(launcher(context, key))
                    .setShortLabel(label)
                    .setLongLabel("Descargar: ${label.lowercase()}")
                    .setIcon(Icon.createWithAdaptiveBitmap(Pictures.badge(context, edition, badge)))
                    .setIntent(Intent(context, MainActivity::class.java).setAction(MainActivity.ACTION_PASTE).putExtra(MainActivity.PRESET, id))
                    .setCategories(setOf(SHARE)).setLongLived(true).setRank(rank).build()
            }
            Settings.shortcuts = stamp
        }.onFailure { Journal.write(context, it) }
    }
}
