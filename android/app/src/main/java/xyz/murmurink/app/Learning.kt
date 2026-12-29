package xyz.murmurink.app

import android.util.JsonReader
import android.util.JsonToken
import org.json.JSONObject

/** Knows from the messages between page and engine whether a handwriting is being learned. onChange may come from any thread. */
class Learning(private val onChange: (Boolean) -> Unit) {
    @Volatile
    private var call: Int? = null // the number of the question that is not answered yet

    fun toEngine(json: String) {
        val message = JSONObject(json)
        when (message.getString("type")) {
            "learn" -> change(message.getInt("call")) // it also ends an earlier one
            "stop-learning" -> change(null)
        }
    }

    fun fromEngine(json: String) {
        if (call == null) return
        val ended = endedCall(json) ?: return
        synchronized(this) { if (ended == call) change(null) }
    }

    @Synchronized
    private fun change(newCall: Int?) {
        call = newCall
        onChange(newCall != null)
    }

    // With a reader, because the learned handwriting in the answer has megabytes that nobody needs here.
    private fun endedCall(json: String): Int? {
        var type = ""
        var number: Int? = null
        JsonReader(json.reader()).use { reader ->
            reader.beginObject()
            while (reader.hasNext()) {
                when (reader.nextName()) {
                    "type" -> type = reader.nextString()
                    "call" -> if (reader.peek() == JsonToken.NULL) reader.skipValue() else number = reader.nextInt()
                    else -> reader.skipValue()
                }
            }
        }
        return number.takeIf { type == "done" || type == "failed" }
    }
}
