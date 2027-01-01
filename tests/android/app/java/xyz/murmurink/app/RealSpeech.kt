package xyz.murmurink.app

import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith

/**
 * The whole app with its real engine. A recording takes the place of the microphone; test_real_speech.py puts it there and
 * compares the words, which are in told.txt in the app's cache.
 */
@RunWith(AndroidJUnit4::class)
class RealSpeech {
    private val screen = Screen()
    private val asked = InstrumentationRegistry.getArguments()

    @Test
    fun dictates() {
        val language = asked.getString("language")!!
        val began = System.currentTimeMillis()
        screen.start()
        screen.tell("start: ${System.currentTimeMillis() - began} ms")
        screen.js("document.querySelector('[name=language][value=$language]').click(); 0")
        if (asked.getString("harakat") == "yes") screen.js("document.querySelector('[name=harakat][value=on]').click(); 0")
        if (asked.getString("handwriting") == "yes") screen.openBackup("made.murmurink")
        useRecording()
        repeat(asked.getString("times", "1").toInt()) { time ->
            val before = screen.text()
            screen.tap("#speak")
            screen.waitFor("Murmurink listens", 60_000) { screen.speakState() == "listening" }
            screen.waitFor("the first words", 60_000) { screen.text() != before }
            screen.waitFor("the recording is over", 90_000) { screen.js("window.testEnded === ${time + 1}") == true || screen.speakState() == "idle" }
            if (screen.speakState() == "listening") screen.tap("#speak")
            screen.waitFor("the last words", 60_000) { screen.speakState() == "idle" }
            screen.tell("message: ${screen.message()}")
        }
        screen.tell("text: ${screen.text()}")
        screen.tell("ink: ${screen.js("document.querySelectorAll('#writing .word img').length")} of ${screen.js("document.querySelectorAll('#writing .word').length")} words")
        assertTrue(screen.text().isNotEmpty())
    }

    // getUserMedia gives the recording, a second of silence at the end included. All else is as with a microphone.
    private fun useRecording() {
        screen.js(
            """
            window.testEnded = 0;
            window.testClip = Uint8Array.from(atob('${screen.cached("clip.wav")}'), (one) => one.charCodeAt(0));
            navigator.mediaDevices.getUserMedia = async () => {
              const context = new AudioContext();
              const source = context.createBufferSource();
              source.buffer = await context.decodeAudioData(window.testClip.slice().buffer);
              const place = context.createMediaStreamDestination();
              source.connect(place);
              source.onended = () => setTimeout(() => window.testEnded++, 1000);
              source.start(context.currentTime + 0.5);
              return place.stream;
            };
            0
            """,
        )
    }
}
