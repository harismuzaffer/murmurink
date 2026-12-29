package xyz.murmurink.app

import android.net.Uri
import android.util.Base64
import android.util.Log
import androidx.activity.result.contract.ActivityResultContracts.CreateDocument
import java.io.File
import java.io.IOException
import kotlin.concurrent.thread

private const val DAY = 24 * 60 * 60 * 1000L // ms

/**
 * Android's "save as" for a picture or a backup. Answers "saved", "cancelled" or "failed". One at a time: a second one,
 * mostly from a second tap, is "cancelled" at once, and the first goes on.
 */
class SaveAs(private val activity: MainActivity) {
    // On the disk, so that nothing is lost if Android ends the app while the user looks for a folder.
    private val waiting = File(activity.cacheDir, "to-save")
    private var isBusy = false
    private var answer: (String) -> Unit = {}

    private val askPicture = activity.registerForActivityResult(CreateDocument("image/png"), ::onPlace)
    private val askFile = activity.registerForActivityResult(CreateDocument("application/octet-stream"), ::onPlace)

    fun save(name: String, base64: String, newAnswer: (String) -> Unit) {
        if (isBusy) return newAnswer("cancelled")
        isBusy = true
        answer = newAnswer
        thread {
            try {
                waiting.writeBytes(Base64.decode(base64, Base64.DEFAULT))
            } catch (error: Exception) { // no room, or not base64
                fail(error)
                return@thread
            }
            activity.runOnUiThread { ask(name) }
        }
    }

    /** Removes what an earlier start has left, unless the user may still be choosing a place for it. */
    fun tidy(mayBeWanted: Boolean) {
        val isOld = System.currentTimeMillis() - waiting.lastModified() > DAY
        if (!mayBeWanted || isOld) waiting.delete()
    }

    private fun ask(name: String) {
        try {
            (if (name.endsWith(".png")) askPicture else askFile).launch(name)
        } catch (error: RuntimeException) { // a phone without a files app
            fail(error)
        }
    }

    private fun onPlace(place: Uri?) {
        isBusy = true // also if Android ended the app meanwhile, and this is a new start
        if (place == null) return finish("cancelled")
        thread {
            try {
                val output = activity.contentResolver.openOutputStream(place, "wt") ?: throw IOException("no output")
                output.use { to -> waiting.inputStream().use { it.copyTo(to) } }
                finish("saved")
            } catch (error: Exception) { // the place may belong to another app, which can fail in any way
                fail(error)
            }
        }
    }

    // Only the kind of error: its text may contain the name of the user's file.
    private fun fail(error: Exception) {
        Log.w(TAG, "Saving failed: ${error.javaClass.simpleName}")
        finish("failed")
    }

    private fun finish(result: String) {
        waiting.delete() // before the next one may write there
        activity.runOnUiThread {
            isBusy = false
            answer(result)
            answer = {}
        }
    }
}
