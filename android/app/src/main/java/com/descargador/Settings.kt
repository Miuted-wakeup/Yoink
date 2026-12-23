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
    var askOnShare by Saved("ask", false)
    var shareLimit by Saved("limit", 1080) // shorter side of the video; 0 for the best one
    var videoFormat by Saved("video", "mp4")
    var audioQuality by Saved("audio", "0")
    var metadata by Saved("metadata", false)
    var cover by Saved("cover", false)
    var subtitles by Saved("subtitles", false)
    var playlist by Saved("playlist", false)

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

    /** Options understood by `bridge.download`. */
    fun engineOptions(): JSONObject = JSONObject()
        .put("video_format", videoFormat).put("audio_quality", audioQuality)
        .put("embed_metadata", metadata).put("embed_thumbnail", cover)
        .put("download_subtitles", subtitles).put("cookies", cookies)
}
