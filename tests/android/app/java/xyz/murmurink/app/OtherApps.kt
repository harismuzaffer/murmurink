package xyz.murmurink.app

import android.app.Activity
import android.app.Instrumentation.ActivityMonitor
import android.app.Instrumentation.ActivityResult
import android.content.Intent
import android.net.Uri
import android.provider.MediaStore
import androidx.core.content.FileProvider
import androidx.test.platform.app.InstrumentationRegistry
import java.io.File
import java.util.concurrent.CopyOnWriteArrayList

/**
 * Answers in the place of the camera, the photo picker, "save as" and the browser, which never open. So the tests see
 * and change nothing of the phone's owner.
 */
class OtherApps(private val answers: (Intent) -> Intent?) : ActivityMonitor() {
    val asked = CopyOnWriteArrayList<Intent>()

    init {
        InstrumentationRegistry.getInstrumentation().addMonitor(this)
    }

    override fun onStartActivity(intent: Intent): ActivityResult? {
        if (intent.action !in OUTSIDE) return null // our own screen, and Android's question about the microphone
        asked += intent
        val answer = answers(intent)
        return ActivityResult(if (answer == null) Activity.RESULT_CANCELED else Activity.RESULT_OK, answer)
    }

    companion object {
        private val OUTSIDE = listOf(
            MediaStore.ACTION_IMAGE_CAPTURE, MediaStore.ACTION_PICK_IMAGES, Intent.ACTION_OPEN_DOCUMENT,
            Intent.ACTION_CREATE_DOCUMENT, Intent.ACTION_VIEW,
        )

        /** A file of the tests that the app can open as if another app had given it. */
        fun file(name: String): File {
            val folder = File(InstrumentationRegistry.getInstrumentation().targetContext.cacheDir, "photos")
            folder.mkdirs()
            return File(folder, name)
        }

        fun addressOf(file: File): Uri {
            val app = InstrumentationRegistry.getInstrumentation().targetContext
            return FileProvider.getUriForFile(app, "${app.packageName}.photos", file)
        }
    }
}
