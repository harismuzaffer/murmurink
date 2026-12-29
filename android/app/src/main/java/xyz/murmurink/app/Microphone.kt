package xyz.murmurink.app

import android.Manifest.permission.RECORD_AUDIO
import android.content.Intent
import android.content.pm.PackageManager.PERMISSION_GRANTED
import android.media.AudioAttributes
import android.media.AudioFocusRequest
import android.media.AudioManager
import android.net.Uri
import android.provider.Settings
import android.webkit.PermissionRequest
import android.webkit.PermissionRequest.RESOURCE_AUDIO_CAPTURE
import androidx.activity.result.contract.ActivityResultContracts.RequestPermission

/** The permission for the microphone, and giving it up when a phone call needs it. */
class Microphone(private val activity: MainActivity, private val onTaken: () -> Unit) {
    private var waiting: PermissionRequest? = null
    private val ask = activity.registerForActivityResult(RequestPermission(), ::onAnswer)

    private val audio = activity.getSystemService(AudioManager::class.java)

    // "Exclusive": music pauses, and messages do not ring into the recording.
    private val focus = AudioFocusRequest.Builder(AudioManager.AUDIOFOCUS_GAIN_TRANSIENT_EXCLUSIVE)
        .setAudioAttributes(AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_ASSISTANT).build())
        .setOnAudioFocusChangeListener { change ->
            if (change == AudioManager.AUDIOFOCUS_LOSS || change == AudioManager.AUDIOFOCUS_LOSS_TRANSIENT) onTaken()
        }
        .build()

    /** The page wants to record. Android asks the user the first time. */
    fun request(request: PermissionRequest) {
        val isOurs = request.origin.toString().trimEnd('/') == ORIGIN
        if (!isOurs || RESOURCE_AUDIO_CAPTURE !in request.resources) return request.deny()
        if (activity.checkSelfPermission(RECORD_AUDIO) == PERMISSION_GRANTED) {
            request.grant(arrayOf(RESOURCE_AUDIO_CAPTURE))
        } else {
            waiting = request
            ask.launch(RECORD_AUDIO)
        }
    }

    /** The page no longer waits, for example because it was reloaded. */
    fun forget(request: PermissionRequest) {
        if (waiting == request) waiting = null
    }

    fun onSpeaking(isSpeaking: Boolean) {
        if (isSpeaking) audio.requestAudioFocus(focus) else audio.abandonAudioFocusRequest(focus)
    }

    private fun onAnswer(isAllowed: Boolean) {
        val request = waiting
        waiting = null
        if (isAllowed) {
            request?.grant(arrayOf(RESOURCE_AUDIO_CAPTURE))
            return
        }
        request?.deny()
        explain()
    }

    private fun explain() {
        val dialog = activity.dialog().setTitle(activity.say(R.string.mic_refused_title))
        val why = activity.say(R.string.mic_refused)
        if (activity.shouldShowRequestPermissionRationale(RECORD_AUDIO)) { // Android will ask again
            dialog.setMessage(why).setPositiveButton(activity.say(R.string.ok), null)
        } else {
            dialog.setMessage("$why\n\n${activity.say(R.string.mic_refused_for_good)}")
                .setPositiveButton(activity.say(R.string.open_settings)) { _, _ -> openSettings() }
                .setNegativeButton(activity.say(R.string.cancel), null)
        }
        dialog.show()
    }

    private fun openSettings() {
        val address = Uri.fromParts("package", activity.packageName, null)
        activity.open(Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, address))
    }
}
