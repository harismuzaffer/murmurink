package xyz.murmurink.app

import android.app.AlertDialog
import android.content.ActivityNotFoundException
import android.content.Context
import android.content.Intent
import android.content.pm.ApplicationInfo
import android.content.res.Configuration
import android.net.Uri
import android.os.Bundle
import android.util.Log
import android.view.ContextThemeWrapper
import android.view.ViewTreeObserver
import android.webkit.ConsoleMessage
import android.webkit.PermissionRequest
import android.webkit.RenderProcessGoneDetail
import android.webkit.ValueCallback
import android.webkit.WebChromeClient
import android.webkit.WebResourceRequest
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.FrameLayout
import android.widget.Toast
import androidx.activity.ComponentActivity
import androidx.activity.SystemBarStyle
import androidx.activity.addCallback
import androidx.activity.enableEdgeToEdge
import androidx.core.net.toUri
import androidx.core.view.ViewCompat
import androidx.core.view.WindowInsetsCompat
import androidx.webkit.JavaScriptReplyProxy
import androidx.webkit.WebMessageCompat
import androidx.webkit.WebViewCompat
import androidx.webkit.WebViewFeature
import org.json.JSONObject
import java.util.Locale

const val TAG = "Murmurink"
private const val OLDEST_WEBVIEW = 125 // Chrome's version; the page uses features that older ones lack
private val NEEDED_OF_WEBVIEW = listOf(
    WebViewFeature.WEB_MESSAGE_LISTENER,
    WebViewFeature.WEB_MESSAGE_ARRAY_BUFFER,
    WebViewFeature.DOCUMENT_START_SCRIPT,
)

/** The one screen: the page of `web/` in a WebView, with everything around it that only Android can do. */
class MainActivity : ComponentActivity() {
    private lateinit var view: WebView
    private lateinit var microphone: Microphone
    private lateinit var files: FileChooser
    private lateinit var saveAs: SaveAs
    private val learning = Learning { isLearning -> runOnUiThread { onLearning(isLearning) } }
    private var engine: Engine? = null
    private var toPage: JavaScriptReplyProxy? = null
    private var language = Locale.getDefault().language // of the page's buttons, so that dialogs speak the same
    private var isPageShown = false
    private var isSpeaking = false
    private var isLearning = false

    override fun onCreate(savedInstanceState: Bundle?) {
        val desk = getColor(R.color.desk)
        enableEdgeToEdge(SystemBarStyle.light(desk, desk), SystemBarStyle.light(desk, desk))
        super.onCreate(savedInstanceState)
        microphone = Microphone(this, onTaken = ::stopSpeaking)
        files = FileChooser(this)
        saveAs = SaveAs(this)
        files.tidy()
        saveAs.tidy(mayBeWanted = savedInstanceState != null)

        if (!isWebViewNewEnough()) {
            askForUpdate()
            return
        }
        view = WebView(this)
        view.setBackgroundColor(desk)
        val frame = FrameLayout(this)
        frame.setBackgroundColor(desk)
        frame.addView(view)
        setContentView(frame)
        keepClearOfBars(frame)
        keepStartScreen(frame)
        setUpPage()
        onBackPressedDispatcher.addCallback(this) { goBack() }
        view.loadUrl(PAGE)
    }

    override fun onStop() {
        super.onStop()
        stopSpeaking() // the page goes on running until the last words are written
    }

    override fun onDestroy() {
        super.onDestroy()
        microphone.onSpeaking(false) // the page may have ended without a word, and music waits for this
        engine?.close()
        if (::view.isInitialized) view.destroy()
    }

    // --- The page

    private fun setUpPage() {
        WebView.setWebContentsDebuggingEnabled(isDebuggable())
        with(view.settings) {
            javaScriptEnabled = true
            domStorageEnabled = true
            allowFileAccess = false
            allowContentAccess = false
            mediaPlaybackRequiresUserGesture = false // the recorder may start later than the press on the button
            textZoom = 100 // the page has its own setting for the size of the writing
        }
        view.webViewClient = Client(PageFiles(assets))
        view.webChromeClient = Chrome()
        val own = setOf(ORIGIN)
        WebViewCompat.addWebMessageListener(view, "khattNative", own) { _, message, _, _, reply -> toEngine(message, reply) }
        WebViewCompat.addWebMessageListener(view, "khattApp", own) { _, message, _, _, reply -> toApp(message, reply) }
        val script = assets.open("app-side.js").bufferedReader().use { it.readText() }
        WebViewCompat.addDocumentStartJavaScript(view, script, own)
    }

    private inner class Client(private val pageFiles: PageFiles) : WebViewClient() {
        override fun shouldInterceptRequest(view: WebView, request: WebResourceRequest) = pageFiles.answer(request.url)

        // Every link that leads away from the page opens in the app it belongs to, mostly the browser.
        override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest): Boolean {
            if (request.url.toString().startsWith(PAGE)) return false
            if (request.url.scheme in listOf("https", "http", "mailto")) open(Intent(Intent.ACTION_VIEW, request.url))
            return true
        }

        override fun onPageCommitVisible(view: WebView, url: String) {
            isPageShown = true
        }

        // Android has ended the page's process, mostly because memory ran out. The page has kept its text.
        override fun onRenderProcessGone(view: WebView, detail: RenderProcessGoneDetail): Boolean {
            Log.w(TAG, "The page's process has ended, crashed: ${detail.didCrash()}")
            recreate()
            return true
        }
    }

    private inner class Chrome : WebChromeClient() {
        override fun onPermissionRequest(request: PermissionRequest) = microphone.request(request)

        override fun onPermissionRequestCanceled(request: PermissionRequest) = microphone.forget(request)

        override fun onShowFileChooser(view: WebView, answer: ValueCallback<Array<Uri>>, wanted: FileChooserParams) =
            files.open(answer, wanted)

        // True keeps it out of Android's log: the page's errors may contain what somebody said.
        override fun onConsoleMessage(message: ConsoleMessage) = !isDebuggable()
    }

    private fun isDebuggable() = applicationInfo.flags and ApplicationInfo.FLAG_DEBUGGABLE != 0

    private fun toEngine(message: WebMessageCompat, reply: JavaScriptReplyProxy) {
        toPage = reply
        val engine = engine ?: Engines.open(applicationContext, ::fromEngine).also { engine = it }
        if (message.type == WebMessageCompat.TYPE_ARRAY_BUFFER) {
            engine.sound(message.arrayBuffer)
        } else {
            learning.toEngine(message.data!!)
            engine.message(message.data!!)
        }
    }

    private fun fromEngine(text: String) {
        learning.fromEngine(text)
        runOnUiThread { toPage?.postMessage(text) }
    }

    private fun toApp(message: WebMessageCompat, reply: JavaScriptReplyProxy) {
        val wish = JSONObject(message.data!!)
        when (val type = wish.getString("type")) {
            "save" -> saveAs.save(wish.getString("name"), wish.getString("data")) { result ->
                // With the number of the question, if the page gave one.
                reply.postMessage(JSONObject().put("type", result).put("id", wish.opt("id")).toString())
            }
            "speaking" -> onSpeaking(wish.getBoolean("on"))
            "photo-dropped" -> files.drop(wish.getString("name"))
            "language" -> language = wish.getString("language")
            else -> Log.w(TAG, "The page asks for something unknown: $type")
        }
    }

    // --- Speaking and learning

    private fun onSpeaking(isSpeaking: Boolean) {
        this.isSpeaking = isSpeaking
        keepScreenOn()
        microphone.onSpeaking(isSpeaking)
    }

    private fun onLearning(isLearning: Boolean) {
        this.isLearning = isLearning
        keepScreenOn()
    }

    // With a dark screen the app is in the background, where Android may freeze or end it.
    private fun keepScreenOn() {
        view.keepScreenOn = isSpeaking || isLearning
    }

    private fun stopSpeaking() {
        if (::view.isInitialized) view.evaluateJavascript("window.khattStop?.()", null)
    }

    // --- The screen

    // The WebView never lies under a bar, a camera hole or the keyboard, so the page needs to know nothing about them.
    private fun keepClearOfBars(frame: FrameLayout) {
        val covering = WindowInsetsCompat.Type.systemBars() or WindowInsetsCompat.Type.displayCutout() or WindowInsetsCompat.Type.ime()
        ViewCompat.setOnApplyWindowInsetsListener(frame) { _, insets ->
            val room = insets.getInsets(covering)
            frame.setPadding(room.left, room.top, room.right, room.bottom)
            WindowInsetsCompat.CONSUMED
        }
    }

    // The start screen stays until the page is drawn, so that no empty one comes in between.
    private fun keepStartScreen(frame: FrameLayout) {
        frame.viewTreeObserver.addOnPreDrawListener(object : ViewTreeObserver.OnPreDrawListener {
            override fun onPreDraw(): Boolean {
                if (isPageShown) frame.viewTreeObserver.removeOnPreDrawListener(this)
                return isPageShown
            }
        })
    }

    private fun goBack() = view.evaluateJavascript("window.khattBack?.() ?? false") { hasClosed ->
        if (hasClosed != "true") moveTaskToBack(true) // not finish(): the page is there at once when the user returns
    }

    // --- Helpers for this screen's parts

    /** A text in the language of the page's buttons. */
    fun say(text: Int): String = inPageLanguage().getString(text)

    /** A short message that goes away by itself. */
    fun tell(text: Int) = Toast.makeText(this, say(text), Toast.LENGTH_LONG).show()

    /** A dialog that reads in the direction of the page's language. */
    fun dialog() = AlertDialog.Builder(ContextThemeWrapper(this, R.style.Theme_Murmurink).apply {
        applyOverrideConfiguration(pageLanguage())
    })

    private fun inPageLanguage(): Context = createConfigurationContext(pageLanguage())

    private fun pageLanguage() = Configuration().apply { setLocale(Locale.forLanguageTag(language)) }

    fun open(intent: Intent) {
        try {
            startActivity(intent)
        } catch (_: ActivityNotFoundException) {
            tell(R.string.no_app)
        }
    }

    // --- A WebView that is too old

    private fun isWebViewNewEnough(): Boolean {
        val version = WebViewCompat.getCurrentWebViewPackage(this)?.versionName?.substringBefore('.')?.toIntOrNull() ?: 0
        return version >= OLDEST_WEBVIEW && NEEDED_OF_WEBVIEW.all(WebViewFeature::isFeatureSupported)
    }

    private fun askForUpdate() {
        val name = WebViewCompat.getCurrentWebViewPackage(this)?.packageName ?: "com.google.android.webview"
        dialog()
            .setMessage(say(R.string.old_webview))
            .setPositiveButton(say(R.string.update)) { _, _ -> open(Intent(Intent.ACTION_VIEW, "market://details?id=$name".toUri())) }
            .setOnDismissListener { finish() }
            .show()
    }
}
