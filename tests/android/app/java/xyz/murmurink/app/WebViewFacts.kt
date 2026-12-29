package xyz.murmurink.app

import android.util.Log
import androidx.test.ext.junit.runners.AndroidJUnit4
import org.junit.Assert.assertEquals
import org.junit.Test
import org.junit.runner.RunWith

/** What the plan in docs/ANDROID.md expects of a WebView. The answers are in the log under "KhattFacts". */
@RunWith(AndroidJUnit4::class)
class WebViewFacts {
    private val screen = Screen()

    @Test
    fun facts() {
        val echo = object {
            var bytes = -1
        }
        Engines.open = { _, reply ->
            object : Engine {
                override fun message(json: String) = Unit
                override fun sound(pcm: ByteArray) {
                    echo.bytes = pcm.size
                    reply("""{"echo":${pcm.size}}""")
                }
                override fun close() = Unit
            }
        }
        screen.app.startActivity(android.content.Intent(screen.app, MainActivity::class.java).addFlags(android.content.Intent.FLAG_ACTIVITY_NEW_TASK))
        screen.waitFor("the page") { screen.js("Boolean(window.khattNative && document.getElementById('speak'))") == true }
        val questions = mapOf(
            "browser" to "navigator.userAgent",
            "isSecureContext" to "isSecureContext",
            "crossOriginIsolated" to "crossOriginIsolated",
            "SharedArrayBuffer" to "typeof SharedArrayBuffer",
            "CompressionStream" to "(await new Response(new Blob(['aaaa']).stream().pipeThrough(new CompressionStream('deflate-raw'))).arrayBuffer()).byteLength",
            "IndexedDB" to "await new Promise((yes, no) => { const r = indexedDB.open('facts'); r.onsuccess = () => yes('opens'); r.onerror = () => no(r.error); })",
            "storage" to "JSON.stringify(await navigator.storage.estimate())",
            "persist" to "await navigator.storage.persist()",
            "locks" to "typeof navigator.locks",
            "caches" to "typeof caches",
            "module worker" to "await new Promise((yes, no) => { const w = new Worker('/static/engine/device/words-worker.js', { type: 'module' }); w.onerror = () => no('refused'); setTimeout(() => yes('starts'), 1500); })",
            "wakeLock" to "typeof navigator.wakeLock",
            "share" to "typeof navigator.share",
            "popover" to "typeof HTMLElement.prototype.showPopover",
            "microphone and worklet" to """await (async () => {
                const stream = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, echoCancellation: false, noiseSuppression: false, autoGainControl: true } });
                const context = new AudioContext({ latencyHint: 'interactive' });
                await context.audioWorklet.addModule('/static/recorder-worklet.js');
                const recorder = new AudioWorkletNode(context, 'recorder', { numberOfOutputs: 0 });
                let chunks = 0, bytes = 0;
                recorder.port.onmessage = ({ data }) => { chunks++; bytes = data.byteLength; };
                context.createMediaStreamSource(stream).connect(recorder);
                await context.resume();
                await new Promise((next) => setTimeout(next, 2000));
                stream.getTracks().forEach((track) => track.stop());
                await context.close();
                return chunks + ' chunks of ' + bytes + ' bytes in 2 s from ' + context.sampleRate + ' Hz';
            })()""",
        )
        for ((name, question) in questions) Log.i("KhattFacts", "$name: ${screen.promised(question)}")
        val answer = screen.promised("await new Promise((yes) => { khattNative.onmessage = ({ data }) => yes(data); khattNative.postMessage(new ArrayBuffer(640)); })")
        Log.i("KhattFacts", "ArrayBuffer to Kotlin: ${echo.bytes} bytes arrived; the page heard $answer")
        assertEquals(640, echo.bytes)
    }
}
