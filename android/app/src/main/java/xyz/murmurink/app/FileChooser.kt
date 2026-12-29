package xyz.murmurink.app

import android.content.ActivityNotFoundException
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.ImageDecoder
import android.net.Uri
import android.util.Log
import android.webkit.ValueCallback
import android.webkit.WebChromeClient.FileChooserParams
import androidx.activity.result.PickVisualMediaRequest
import androidx.activity.result.contract.ActivityResultContracts.OpenDocument
import androidx.activity.result.contract.ActivityResultContracts.PickMultipleVisualMedia
import androidx.activity.result.contract.ActivityResultContracts.PickVisualMedia.ImageOnly
import androidx.activity.result.contract.ActivityResultContracts.TakePicture
import androidx.core.content.FileProvider
import java.io.File
import java.util.UUID
import kotlin.concurrent.thread
import kotlin.math.roundToInt

private const val MAX_PHOTOS = 5 // as many as the page takes
private const val JPEG_QUALITY = 95
private val READABLE = listOf("image/jpeg", "image/png", "image/webp") // by the page
private const val MOST_PIXELS = 60_000_000L // that the page takes: web/engine/learning/picture.js
private const val LONG_SIDE = 4000 // of a converted photo; learning uses 2800

/** Answers `<input type="file">`: photos from the gallery or the camera, or any file for a backup. */
class FileChooser(private val activity: MainActivity) {
    private var answer: ValueCallback<Array<Uri>>? = null
    private var photo: File? = null // that the camera is asked to write
    private val folder = File(activity.cacheDir, "photos")

    private val pickPhotos = activity.registerForActivityResult(PickMultipleVisualMedia(MAX_PHOTOS), ::makeReadable)
    private val pickFile = activity.registerForActivityResult(OpenDocument()) { uri -> finish(listOfNotNull(uri)) }
    private val takePhoto = activity.registerForActivityResult(TakePicture()) { isTaken ->
        makeReadable(listOfNotNull(photo?.takeIf { isTaken }?.let(::addressOf)))
    }

    fun open(newAnswer: ValueCallback<Array<Uri>>, wanted: FileChooserParams): Boolean {
        finish(emptyList()) // an earlier question that was never answered
        answer = newAnswer
        val isForPhotos = wanted.acceptTypes.any { it.startsWith("image/") }
        if (isForPhotos) askWhichPhotos() else launch { pickFile.launch(arrayOf("*/*")) }
        return true
    }

    /** The page will not read this photo any more. One of the user's own has no copy here, and nothing happens. */
    fun drop(name: String) {
        folder.listFiles()?.find { it.name == name }?.delete()
    }

    /** Removes all photos of an earlier start. Only for a new page: an older one may still read them. */
    fun tidy() {
        folder.deleteRecursively()
    }

    private fun askWhichPhotos() {
        val ways = arrayOf(activity.say(R.string.take_photo), activity.say(R.string.choose_photos))
        activity.dialog()
            .setTitle(activity.say(R.string.photos_title))
            .setItems(ways) { _, way ->
                launch { if (way == 0) startCamera() else pickPhotos.launch(PickVisualMediaRequest(ImageOnly)) }
            }
            .setOnCancelListener { finish(emptyList()) }
            .show()
    }

    private fun startCamera() {
        val file = newFile()
        photo = file
        takePhoto.launch(addressOf(file))
    }

    private fun launch(start: () -> Unit) {
        try {
            start()
        } catch (_: ActivityNotFoundException) {
            finish(emptyList())
            activity.tell(R.string.no_app)
        }
    }

    // Many phones store photos as HEIC, and some with more pixels than the page takes. Android can read those.
    private fun makeReadable(photos: List<Uri>) {
        val asked = answer ?: return // nobody waits: the page that asked is gone
        answer = null // a question that comes meanwhile gets its own photos
        thread {
            val readable = photos.map { uri -> toReadable(uri) }
            activity.runOnUiThread {
                if (null in readable) activity.tell(R.string.photo_unreadable)
                asked.onReceiveValue(readable.filterNotNull().toTypedArray().takeIf { it.isNotEmpty() })
            }
        }
    }

    private fun toReadable(uri: Uri): Uri? = try {
        if (activity.contentResolver.getType(uri) in READABLE && !isTooLarge(uri)) uri else toJpeg(uri)
    } catch (error: Exception) { // the photo may belong to another app, which can fail in any way
        cannotRead(error)
    } catch (error: OutOfMemoryError) {
        cannotRead(error)
    }

    private fun isTooLarge(uri: Uri): Boolean {
        val size = BitmapFactory.Options().apply { inJustDecodeBounds = true }
        activity.contentResolver.openInputStream(uri)?.use { BitmapFactory.decodeStream(it, null, size) }
        return size.outWidth.toLong() * size.outHeight > MOST_PIXELS
    }

    private fun toJpeg(uri: Uri): Uri {
        val source = ImageDecoder.createSource(activity.contentResolver, uri)
        val picture = ImageDecoder.decodeBitmap(source) { decoder, about, _ ->
            decoder.allocator = ImageDecoder.ALLOCATOR_SOFTWARE // the pixels are needed here, not on the screen
            val size = about.size
            val share = LONG_SIDE.toDouble() / maxOf(size.width, size.height)
            // Here, so that a photo of 200 megapixels never lies in the memory as a whole.
            if (share < 1) {
                decoder.setTargetSize(maxOf(1, (size.width * share).roundToInt()), maxOf(1, (size.height * share).roundToInt()))
            }
        }
        val file = newFile()
        file.outputStream().use { picture.compress(Bitmap.CompressFormat.JPEG, JPEG_QUALITY, it) }
        picture.recycle()
        return addressOf(file)
    }

    // Only the kind of error: its text may contain the name of the user's photo.
    private fun cannotRead(error: Throwable): Uri? {
        Log.w(TAG, "A chosen photo cannot be read: ${error.javaClass.simpleName}")
        return null
    }

    private fun newFile(): File {
        folder.mkdirs()
        return File(folder, "${UUID.randomUUID()}.jpg")
    }

    private fun addressOf(file: File) = FileProvider.getUriForFile(activity, "${activity.packageName}.photos", file)

    private fun finish(files: List<Uri>) {
        answer?.onReceiveValue(files.toTypedArray().takeIf { it.isNotEmpty() })
        answer = null
    }
}
