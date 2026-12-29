package xyz.murmurink.app

import org.json.JSONArray
import org.json.JSONObject

private const val SAMPLES_PER_WORD = 8000 // half a second
private const val SAMPLE_RATE = 16000.0
private val WORDS = "one two three four five six seven eight nine ten".split(" ")

/**
 * In the place of the native engine: "hears" the next word of a list every half second, whatever is said. Learning a
 * handwriting goes on until the page or the test ends it.
 */
class FixedWords(private val reply: (String) -> Unit) : Engine {
    val heard = mutableListOf<String>()
    var starts = 0
        private set
    var isStopped = false
        private set
    var learning: JSONObject? = null // the page's question, while it is not answered
        private set
    private var recording: Any? = null
    private var samples = 0
    private var given = 0 // samples that have become words

    override fun message(json: String) {
        val message = JSONObject(json)
        when (message.getString("type")) {
            "abilities" -> done(message, JSONObject("""{"languages":["ar","en","ur"],"harakat":false,"notice":false,"learning":true}"""))
            "load" -> done(message, JSONObject("""{"ms":1,"memory":1}"""))
            "start" -> start(message.get("recording"))
            "stop" -> stop()
            "learn" -> learning = message
            "stop-learning" -> learning = null
        }
    }

    override fun sound(pcm: ByteArray) {
        if (recording == null) return
        val count = pcm.size / 2
        samples += count
        val events = JSONArray()
        while (samples - given >= SAMPLES_PER_WORD) events.put(nextWord())
        answer("heard", events).put("samples", count).put("seconds", samples / SAMPLE_RATE).put("readings", 0).put("memory", 1).send()
    }

    override fun close() = Unit

    fun showProgress(share: Double) = answerLearning("progress").put("share", share).send()

    fun failLearning() {
        val answer = answerLearning("failed").put("code", "learning_failed").put("reason", "a test").put("page", JSONObject.NULL)
        learning = null
        answer.send()
    }

    private fun answerLearning(type: String) = JSONObject().put("type", type).put("call", learning!!.get("call"))

    private fun start(number: Any) {
        recording = number
        samples = 0
        given = 0
        starts++
        isStopped = false
    }

    private fun stop() {
        answer("finished", JSONArray()).send()
        recording = null
        isStopped = true
    }

    private fun nextWord(): JSONObject {
        val word = WORDS[heard.size % WORDS.size]
        heard += word
        val start = given / SAMPLE_RATE
        given += SAMPLES_PER_WORD
        val said = JSONObject().put("text", word).put("start", start).put("end", start + 0.4)
        return JSONObject().put("type", "commit").put("words", JSONArray().put(said))
    }

    private fun answer(type: String, events: JSONArray) =
        JSONObject().put("type", type).put("recording", recording).put("events", events).put("ms", 1)

    private fun done(question: JSONObject, result: JSONObject) =
        JSONObject().put("type", "done").put("call", question.get("call")).put("result", result).send()

    private fun JSONObject.send() = reply(toString())
}
