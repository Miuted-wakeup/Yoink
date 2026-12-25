package com.descargador

import android.content.Context
import android.content.SharedPreferences
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import org.json.JSONObject
import java.io.File
import kotlin.reflect.KProperty

private val registry = mutableListOf<Saved<*>>()
private lateinit var store: SharedPreferences

/** Preference that is stored as soon as it changes and refreshes the screens that show it. */
class Saved<T : Any>(private val key: String, initial: T) {
    private var current by mutableStateOf(initial)

    init {
        registry.add(this)
    }

    @Suppress("UNCHECKED_CAST")
    fun read() {
        store.all[key]?.let { current = it as T }
    }

    operator fun getValue(owner: Any?, property: KProperty<*>): T = current

    operator fun setValue(owner: Any?, property: KProperty<*>, value: T) {
        if (value == current) return
        current = value
        val editor = store.edit()
        when (value) {
            is Boolean -> editor.putBoolean(key, value)
            is Int -> editor.putInt(key, value)
            else -> editor.putString(key, value.toString())
        }
        editor.apply()
    }
}

object Settings {
    private lateinit var files: File

    var edition by Saved("edition", "rias")
    var askOnShare by Saved("ask", true)
    private var recent by Saved("formats", "")

    /** Formats chosen in the share panel, the last one first. */
    var formats: List<String>
        get() = recent.split(',')
        set(value) {
            recent = value.distinct().joinToString(",")
        }
    var widgetSample by Saved("widget_sample", "") // edition and version that the menu of widgets shows
    var widgetScene by Saved("widget_scene", "") // what the widgets show, so they are not drawn twice
    var widgetTried by Saved("widget_tried", 0) // hour of the last attempt to change it
    var shortcuts by Saved("shortcuts", "") // edition and version of the direct shortcuts
    var engine by Saved("engine", "") // versions of yt-dlp and gallery-dl, "2026.12.12-1.32.23", known since the first use
    var autoUpdate by Saved("auto_update", true)
    var looked by Saved("looked", 0) // hour of the last search for updates
    var latest by Saved("latest", "") // last version of the app that the repository had
    var seenVersion by Saved("seen_version", "") // last version whose changes window was shown
    var noticedVersion by Saved("noticed_version", "") // newest version whose update notice was dismissed
    var afterFaces by Saved("after_faces", "") // last random face shown after updating, per edition
    var shareLimit by Saved("limit", 1080) // shorter side of the video; 0 for the best one
    var videoFormat by Saved("video", "mp4")
    var audioQuality by Saved("audio", "0")
    var metadata by Saved("metadata", false)
    var cover by Saved("cover", false)
    var subtitles by Saved("subtitles", false)
    var playlist by Saved("playlist", false)
    var ownPlayer by Saved("own_player", true) // for videos and sounds, instead of another app

    /** Path of the cookies of the sessions opened by the user; empty without any. */
    var cookies by mutableStateOf("")
        private set

    val cookiesFile get() = File(files, "cookies.txt")

    fun load(context: Context) {
        files = context.filesDir
        store = context.getSharedPreferences("settings", Context.MODE_PRIVATE)
        registry.forEach { it.read() }
        refreshCookies()
    }

    fun refreshCookies() {
        cookies = cookiesFile.takeIf { it.length() > 0 }?.path.orEmpty()
    }

    /** Options understood by `bridge.download`; [audio] replaces the usual quality of the audio. */
    fun engineOptions(audio: String?): JSONObject = JSONObject()
        .put("video_format", videoFormat).put("audio_quality", audio ?: audioQuality)
        .put("embed_metadata", metadata).put("embed_thumbnail", cover)
        .put("download_subtitles", subtitles).put("cookies", cookies)
}
