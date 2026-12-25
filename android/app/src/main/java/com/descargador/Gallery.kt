package com.descargador

import android.content.ContentValues
import android.content.Context
import android.content.Intent
import android.graphics.Bitmap
import android.net.Uri
import android.provider.MediaStore
import android.provider.OpenableColumns
import android.util.Size
import android.webkit.MimeTypeMap
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.asImageBitmap
import java.io.File
import java.io.InputStream

/** Copies finished files to the shared folders of the phone. */
object Gallery {
    private const val FOLDER = "Yoink"

    fun publish(context: Context, file: File, subfolder: String): SavedFile {
        val mime = MimeTypeMap.getSingleton().getMimeTypeFromExtension(file.extension.lowercase())
            ?: "application/octet-stream"
        return file.inputStream().use { save(context, it, file.name, mime, subfolder) }
    }

    /** Keep a file that another app shared directly. */
    fun publish(context: Context, uri: Uri): SavedFile {
        val resolver = context.contentResolver
        val mime = resolver.getType(uri) ?: "application/octet-stream"
        val name = resolver.query(uri, arrayOf(OpenableColumns.DISPLAY_NAME), null, null, null)?.use {
            if (it.moveToFirst()) it.getString(0) else null
        } ?: "compartido-${System.currentTimeMillis()}.${MimeTypeMap.getSingleton().getExtensionFromMimeType(mime) ?: "bin"}"
        val input = resolver.openInputStream(uri) ?: error("La app no entregó el archivo.")
        return input.use { save(context, it, name, mime, "") }
    }

    private fun save(context: Context, input: InputStream, name: String, mime: String, subfolder: String): SavedFile {
        val (collection, base) = when (mime.substringBefore('/')) {
            "video" -> MediaStore.Video.Media.getContentUri(MediaStore.VOLUME_EXTERNAL_PRIMARY) to "Movies"
            "image" -> MediaStore.Images.Media.getContentUri(MediaStore.VOLUME_EXTERNAL_PRIMARY) to "Pictures"
            "audio" -> MediaStore.Audio.Media.getContentUri(MediaStore.VOLUME_EXTERNAL_PRIMARY) to "Music"
            else -> downloads() to "Download"
        }
        val resolver = context.contentResolver
        val folder = "$FOLDER/$subfolder".trimEnd('/')
        fun insert(target: Uri, root: String) = resolver.insert(target, ContentValues().apply {
            put(MediaStore.MediaColumns.DISPLAY_NAME, name)
            put(MediaStore.MediaColumns.MIME_TYPE, mime)
            put(MediaStore.MediaColumns.RELATIVE_PATH, "$root/$folder")
            put(MediaStore.MediaColumns.IS_PENDING, 1)
        })
        // A type that the gallery does not know goes to the downloads folder.
        val uri = runCatching { insert(collection, base) }.getOrNull() ?: insert(downloads(), "Download")
            ?: error("Android no permitió guardar el archivo.")
        try {
            val size = resolver.openOutputStream(uri)?.use { input.copyTo(it, 1 shl 16) }
                ?: error("Android no permitió guardar el archivo.")
            resolver.update(uri, ContentValues().apply { put(MediaStore.MediaColumns.IS_PENDING, 0) }, null, null)
            return SavedFile(uri, name, mime, size)
        } catch (error: Exception) {
            resolver.delete(uri, null, null)
            throw error
        }
    }

    private fun downloads() = MediaStore.Downloads.getContentUri(MediaStore.VOLUME_EXTERNAL_PRIMARY)

    /** Ids of the files of this app that can be seen in the gallery: neither deleted nor in its trash. */
    fun ids(context: Context): Set<Long>? = runCatching {
        val files = MediaStore.Files.getContentUri(MediaStore.VOLUME_EXTERNAL_PRIMARY)
        context.contentResolver.query(files, arrayOf(MediaStore.MediaColumns._ID), null, null, null)?.use {
            buildSet { while (it.moveToNext()) add(it.getLong(0)) }
        }
    }.getOrNull()

    fun delete(context: Context, uri: Uri) {
        runCatching { context.contentResolver.delete(uri, null, null) }
        History.remove(uri.toString())
    }

    fun viewIntent(uri: Uri, mime: String): Intent = Intent(Intent.ACTION_VIEW).setDataAndType(uri, mime)
        .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_ACTIVITY_NEW_TASK)

    fun shareIntent(uris: List<Uri>, mime: String): Intent {
        val intent = if (uris.size == 1) Intent(Intent.ACTION_SEND).putExtra(Intent.EXTRA_STREAM, uris[0])
        else Intent(Intent.ACTION_SEND_MULTIPLE).putParcelableArrayListExtra(Intent.EXTRA_STREAM, ArrayList(uris))
        intent.setType(mime).addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
        return Intent.createChooser(intent, null).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
    }

    /** Small picture of a file, or null if it has none. It blocks. */
    fun picture(context: Context, uri: Uri, width: Int, height: Int): ImageBitmap? = runCatching {
        val small = context.contentResolver.loadThumbnail(uri, Size(width, height), null)
        (small.copy(Bitmap.Config.HARDWARE, false) ?: small).asImageBitmap()
    }.getOrNull()

    fun open(context: Context, uri: Uri, mime: String): Boolean =
        runCatching { context.startActivity(viewIntent(uri, mime)) }.isSuccess
}
