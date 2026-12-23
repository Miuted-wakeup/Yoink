package com.descargador

import android.content.Context
import java.io.File
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

/** Record of errors that can be copied from the settings. The engine writes in the same file. */
object Journal {
    private fun file(context: Context) = File(context.filesDir, "log.txt")

    fun write(context: Context, error: Throwable) = write(context, error.stackTraceToString())

    fun write(context: Context, text: String) {
        runCatching {
            val time = SimpleDateFormat("MM-dd HH:mm:ss", Locale.US).format(Date())
            file(context).appendText("$time app: $text\n")
        }
    }

    fun read(context: Context): String = runCatching { file(context).readText().takeLast(30_000) }.getOrDefault("")
}
