package xyz.murmurink.app

import android.content.Intent
import android.graphics.Point
import android.util.Base64
import android.view.View
import android.view.ViewGroup
import android.webkit.WebView
import androidx.test.platform.app.InstrumentationRegistry
import androidx.test.runner.lifecycle.ActivityLifecycleMonitorRegistry
import androidx.test.runner.lifecycle.Stage
import androidx.test.uiautomator.UiDevice
import org.json.JSONArray
import java.io.File
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit

private const val PATIENCE = 30_000L // ms

/** The app as a test sees it: starts it, touches the page with real taps, and asks the page about itself. */
class Screen {
    private val instrumentation = InstrumentationRegistry.getInstrumentation()
    val app = instrumentation.targetContext
    val device: UiDevice = UiDevice.getInstance(instrumentation)

    fun start() {
        val intent = Intent(app, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        app.startActivity(intent)
        waitFor("the page is ready") { js("document.getElementById('speak')?.dataset.state === 'idle' && Boolean(window.khattBack)") == true }
        device.waitForIdle()
    }

    /** The activity that exists now, also when the app is left. */
    fun activity(): MainActivity? {
        var found: MainActivity? = null
        instrumentation.runOnMainSync {
            val monitor = ActivityLifecycleMonitorRegistry.getInstance()
            found = Stage.entries.filter { it != Stage.DESTROYED }.flatMap(monitor::getActivitiesInStage)
                .filterIsInstance<MainActivity>().firstOrNull()
        }
        return found
    }

    fun view(): WebView? = activity()?.let { find(it.window.decorView) }

    private fun find(view: View): WebView? = when (view) {
        is WebView -> view
        is ViewGroup -> (0 until view.childCount).firstNotNullOfOrNull { find(view.getChildAt(it)) }
        else -> null
    }

    /** The value of a JavaScript expression in the page; null if there is no page now. */
    fun js(expression: String): Any? {
        val view = view() ?: return null
        val done = CountDownLatch(1)
        var answer = "null"
        instrumentation.runOnMainSync {
            view.evaluateJavascript(expression) {
                answer = it
                done.countDown()
            }
        }
        done.await(5, TimeUnit.SECONDS)
        return JSONArray("[$answer]").get(0).takeIf { it.toString() != "null" }
    }

    /** The value of a promise. */
    fun promised(expression: String): Any? {
        js("window.testAnswer = undefined; (async () => $expression)().then((x) => window.testAnswer = [x], (e) => window.testAnswer = ['failed: ' + (e.code ?? e)]); 0")
        waitFor("an answer to $expression") { js("window.testAnswer !== undefined") == true }
        return js("window.testAnswer[0]")
    }

    fun waitFor(what: String, patience: Long = PATIENCE, isTrue: () -> Boolean) {
        val end = System.currentTimeMillis() + patience
        while (!isTrue()) {
            if (System.currentTimeMillis() > end) throw AssertionError("Waited in vain: $what. ${state()}")
            Thread.sleep(100)
        }
    }

    private fun state() = "The page: ${js("document.getElementById('speak')?.dataset.state + ', ' + document.getElementById('message')?.textContent")}"

    /** Touches the middle of an element, as a finger does. */
    fun tap(selector: String) {
        waitFor("$selector is on the page") { js("(document.querySelector('$selector')?.getBoundingClientRect().width ?? 0) > 0") == true }
        js("document.querySelector('$selector').scrollIntoView({ block: 'nearest', behavior: 'instant' }); 0")
        val place = js("(() => { const b = document.querySelector('$selector').getBoundingClientRect(); return (b.x + b.width / 2) + ' ' + (b.y + b.height / 2) })()")
        val (x, y) = (place as String).split(" ").map(String::toDouble)
        val at = onScreen(x, y)
        device.click(at.x, at.y)
    }

    /** A place on the page, given in its own pixels, as a place on the screen. */
    fun onScreen(x: Double, y: Double): Point {
        val view = view()!!
        val corner = IntArray(2)
        view.getLocationOnScreen(corner)
        val density = view.resources.displayMetrics.density
        return Point((corner[0] + x * density).toInt(), (corner[1] + y * density).toInt())
    }

    fun speakState() = js("document.getElementById('speak').dataset.state")

    fun text() = js("[...document.querySelectorAll('#writing .word')].map((word) => word.dataset.text).join(' ')") as String? ?: ""

    fun message() = js("document.getElementById('message').textContent") as String? ?: ""

    /** Opens a file of the app's cache as if it had been chosen for "Open a backup". */
    fun openBackup(name: String) {
        js(
            """
            {
              const chosen = new DataTransfer();
              chosen.items.add(new File([Uint8Array.from(atob('${cached(name)}'), (one) => one.charCodeAt(0))], '$name'));
              const field = document.getElementById('backup-file');
              field.files = chosen.files;
              field.dispatchEvent(new Event('change'));
              0
            }
            """,
        )
        waitFor("the handwriting is chosen") { js("document.getElementById('hand-name').textContent") == "made" }
    }

    /** A file that the tests on the computer have put into the app's cache, in base64. */
    fun cached(name: String): String = Base64.encodeToString(File(app.cacheDir, name).readBytes(), Base64.NO_WRAP)

    /** Puts text where the cursor is, also Arabic, which `type` cannot. */
    fun insert(text: String) {
        tap("#writing")
        waitFor("the text field") { js("document.activeElement.tagName") == "TEXTAREA" }
        js("document.execCommand('insertText', false, '$text')")
        waitFor("the words are written") { text() == text }
    }

    /** What the tests on the computer read afterwards. */
    fun tell(what: String) = File(app.cacheDir, "told.txt").appendText("$what\n")

    /** Types with the keyboard, letter by letter. */
    fun type(text: String) = instrumentation.sendStringSync(text)
}
