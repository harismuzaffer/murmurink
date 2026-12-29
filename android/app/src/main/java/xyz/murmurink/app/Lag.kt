package xyz.murmurink.app

import android.util.Log
import org.json.JSONObject
import kotlin.math.max

private const val RATE = 16000.0 // samples of 2 bytes in a second
private const val STEP = 1.0 // seconds of lag that are worth a line in the log

/** How far the recogniser is behind the speaker, in the log of a debug build. Numbers only, never what was said. */
class Lag {
    private var isRecording = false
    private var sent = 0.0 // seconds of sound
    private var most = 0.0
    private var worked = 0.0 // seconds
    private var told = 0.0

    @Synchronized
    fun toEngine(json: String) {
        when (JSONObject(json).optString("type")) {
            "start" -> {
                isRecording = true
                sent = 0.0
                most = 0.0
                worked = 0.0
                told = 0.0
            }
            "stop" -> Log.i(TAG, "lag: stopped after %.1f s".format(sent))
            "cancel" -> isRecording = false
        }
    }

    @Synchronized
    fun sound(bytes: Int) {
        if (isRecording) sent += bytes / 2 / RATE
    }

    @Synchronized
    fun fromEngine(json: String) {
        if (!isRecording) return // the answers of learning are megabytes long
        val answer = JSONObject(json)
        worked += answer.optDouble("ms", 0.0) / 1000
        when (answer.optString("type")) {
            "heard" -> note(sent - answer.getDouble("seconds"))
            "finished", "failed" -> {
                isRecording = false
                Log.i(TAG, "lag: %s, %.1f s of sound, %.1f s of work, at most %.1f s behind"
                    .format(answer.getString("type"), sent, worked, most))
            }
        }
    }

    private fun note(behind: Double) {
        most = max(most, behind)
        if (behind > told + STEP || behind < told - STEP) {
            told = behind
            Log.i(TAG, "lag: %.1f s behind after %.1f s".format(behind, sent))
        }
    }
}
