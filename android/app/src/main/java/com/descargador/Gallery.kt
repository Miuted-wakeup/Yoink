package com.descargador

import android.content.ContentValues
import android.content.Context
import android.content.Intent
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.ImageDecoder
import android.media.MediaMetadataRetriever
import android.net.Uri
import android.provider.MediaStore
import android.provider.OpenableColumns
import android.util.Size
import android.webkit.MimeTypeMap
import androidx.compose.ui.unit.IntSize
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.asImageBitmap
import java.io.File
import java.io.InputStream
import java.nio.ByteBuffer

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

    /** Checks whether a gallery uri can still be opened for reading. It blocks. */
    fun exists(context: Context, uri: Uri): Boolean = runCatching {
        context.contentResolver.openAssetFileDescriptor(uri, "r")?.use { true } ?: false
    }.getOrDefault(false)

    /** Small picture bitmap of a file, or null if it has none. Falls back to embedded cover for audio. It blocks. */
    fun pictureBitmap(context: Context, uri: Uri, width: Int, height: Int, mime: String = ""): Bitmap? {
        val loaded = runCatching { context.contentResolver.loadThumbnail(uri, Size(width, height), null) }.getOrNull()
        val raw = loaded ?: if (mime.startsWith("audio/", ignoreCase = true)) embeddedArt(context, uri, width, height) else null
        if (raw == null) return null
        val hw = runCatching { raw.copy(Bitmap.Config.HARDWARE, false) }.getOrNull()
        return if (hw != null && hw !== raw) {
            raw.recycle()
            hw
        } else {
            raw
        }
    }

    private fun embeddedArt(context: Context, uri: Uri, width: Int, height: Int): Bitmap? {
        val retriever = MediaMetadataRetriever()
        return try {
            retriever.setDataSource(context, uri)
            val bytes = retriever.embeddedPicture ?: return null
            runCatching {
                ImageDecoder.decodeBitmap(ImageDecoder.createSource(ByteBuffer.wrap(bytes))) { decoder, info, _ ->
                    decoder.allocator = ImageDecoder.ALLOCATOR_HARDWARE
                    val target = maxOf(width, height).coerceAtLeast(1)
                    val largest = maxOf(info.size.width, info.size.height)
                    if (largest > target) {
                        val scale = target.toFloat() / largest
                        decoder.setTargetSize(maxOf(1, (info.size.width * scale).toInt()), maxOf(1, (info.size.height * scale).toInt()))
                    }
                }
            }.getOrElse {
                val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
                BitmapFactory.decodeByteArray(bytes, 0, bytes.size, bounds)
                var sample = 1
                val target = maxOf(width, height).coerceAtLeast(1)
                while (bounds.outWidth / sample > target * 2 || bounds.outHeight / sample > target * 2) sample *= 2
                BitmapFactory.decodeByteArray(bytes, 0, bytes.size, BitmapFactory.Options().apply { inSampleSize = sample })
            }
        } catch (_: Exception) {
            null
        } finally {
            runCatching { retriever.release() }
        }
    }

    /** Small picture of a file, or null if it has none. It blocks. */
    fun picture(context: Context, uri: Uri, width: Int, height: Int, mime: String = ""): ImageBitmap? =
        pictureBitmap(context, uri, width, height, mime)?.asImageBitmap()

    /** Width and height of a video as it is seen; zero if the gallery does not know them. */
    fun shape(context: Context, uri: Uri): IntSize = runCatching {
        val columns = arrayOf(MediaStore.MediaColumns.WIDTH, MediaStore.MediaColumns.HEIGHT, MediaStore.MediaColumns.ORIENTATION)
        context.contentResolver.query(uri, columns, null, null, null)?.use {
            if (!it.moveToFirst()) null
            else if (it.getInt(2) % 180 == 0) IntSize(it.getInt(0), it.getInt(1)) else IntSize(it.getInt(1), it.getInt(0))
        }
    }.getOrNull() ?: IntSize.Zero

    /** In the app that the phone has for it. */
    fun open(context: Context, uri: Uri, mime: String): Boolean =
        runCatching { context.startActivity(viewIntent(uri, mime)) }.isSuccess

    /** Videos and sounds go to the player of this app, unless the user prefers another one. */
    fun show(context: Context, uri: Uri, mime: String, title: String): Boolean {
        val own = own(context, uri, mime, title) ?: return open(context, uri, mime)
        context.startActivity(own)
        return true
    }

    /** The same for a notification or a widget, which are not in any window of this app. */
    fun showIntent(context: Context, uri: Uri, mime: String, title: String): Intent =
        own(context, uri, mime, title)?.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK) ?: viewIntent(uri, mime)

    private fun own(context: Context, uri: Uri, mime: String, title: String): Intent? =
        if (Settings.ownPlayer && Clip.kind(mime) != null) PlayerActivity.intent(context, uri, mime, title) else null
}
