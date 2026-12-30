package xyz.murmurink.app

import android.content.ClipData
import android.content.Intent
import android.content.pm.ActivityInfo
import android.content.pm.ApplicationInfo
import android.content.pm.PackageManager.GET_PERMISSIONS
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Color
import android.graphics.Rect
import android.media.AudioAttributes
import android.media.AudioFocusRequest
import android.media.AudioManager
import android.net.Uri
import android.os.Handler
import android.os.Looper
import android.provider.MediaStore
import android.util.Base64
import android.webkit.WebView
import androidx.core.content.IntentCompat
import androidx.core.view.ViewCompat
import androidx.core.view.WindowInsetsCompat
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import androidx.test.uiautomator.By
import androidx.test.uiautomator.BySelector
import androidx.test.uiautomator.StaleObjectException
import androidx.test.uiautomator.Until
import androidx.webkit.WebViewCompat
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import java.io.File
import java.util.concurrent.CopyOnWriteArrayList
import java.util.regex.Pattern

/** Each test runs in a process of its own, started by test_app.py, which also says what it needs beforehand. */
@RunWith(AndroidJUnit4::class)
class AppTest {
    private val screen = Screen()
    private val device = screen.device
    private lateinit var engine: FixedWords

    @Before
    fun useFixedWords() {
        Engines.open = { _, reply -> FixedWords(reply).also { engine = it } }
    }

    // --- The microphone

    @Test
    fun asksForMicrophoneAtFirstPress() {
        screen.start()
        assertFalse("asked too early", device.hasObject(ALLOW))
        screen.tap("#speak")
        answer(ALLOW)
        waitForWords(2)
        stop()
        assertEquals(engine.heard.joinToString(" "), screen.text())
    }

    @Test
    fun explainsWhenRefused() {
        screen.start()
        refuse()
        find(By.text(screen.app.getString(R.string.mic_refused)))
        assertFalse("Android asks again, so no way to the settings yet", device.hasObject(By.text(OPEN_SETTINGS)))
        touch(button("OK"))
        screen.waitFor("the page is idle again") { screen.speakState() == "idle" }

        refuse() // the second time Android takes it as "never"
        touch(button("Open settings"))
        find(By.pkg("com.android.settings"))
    }

    @Test
    fun turningThePhoneKeepsTheRecording() {
        speak()
        waitForWords(2)
        val before = screen.activity()
        turn(ActivityInfo.SCREEN_ORIENTATION_LANDSCAPE)
        screen.waitFor("the page lies on its side") { screen.js("innerWidth > innerHeight") == true }
        waitForWords(engine.heard.size + 2)
        turn(ActivityInfo.SCREEN_ORIENTATION_PORTRAIT)
        screen.waitFor("the page stands again") { screen.js("innerWidth < innerHeight") == true }
        assertTrue("the screen was made anew", before === screen.activity())
        stop()
        assertEquals("one recording", 1, engine.starts)
        assertEquals(engine.heard.joinToString(" "), screen.text())
    }

    @Test
    fun leavingStopsTheMicrophoneAndKeepsTheWords() {
        speak()
        waitForWords(2)
        assertTrue("the screen may go dark", screen.view()!!.keepScreenOn)
        device.pressHome()
        screen.waitFor("the recording has ended") { engine.isStopped && screen.speakState() == "idle" }
        assertEquals(engine.heard.joinToString(" "), screen.text())
        screen.waitFor("the screen may go dark again") { !screen.view()!!.keepScreenOn }
        val audio = screen.app.getSystemService(AudioManager::class.java)
        screen.waitFor("Android's microphone is off") { audio.activeRecordingConfigurations.isEmpty() }
    }

    @Test
    fun losingTheSoundStopsTheMicrophone() {
        speak()
        waitForWords(2)
        val audio = screen.app.getSystemService(AudioManager::class.java)
        val call = AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_VOICE_COMMUNICATION).build()
        audio.requestAudioFocus(AudioFocusRequest.Builder(AudioManager.AUDIOFOCUS_GAIN_TRANSIENT).setAudioAttributes(call)
            .setOnAudioFocusChangeListener {}.build())
        screen.waitFor("the recording has ended") { engine.isStopped && screen.speakState() == "idle" }
        assertEquals(engine.heard.joinToString(" "), screen.text())
    }

    @Test
    fun musicGoesOnWhenThePageDiesWhileSomebodySpeaks() {
        screen.start()
        val changes = CopyOnWriteArrayList<Int>()
        val music = AudioFocusRequest.Builder(AudioManager.AUDIOFOCUS_GAIN)
            .setAudioAttributes(AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_MEDIA).build())
            .setOnAudioFocusChangeListener({ changes += it }, Handler(Looper.getMainLooper())).build()
        val audio = screen.app.getSystemService(AudioManager::class.java)
        assertEquals(AudioManager.AUDIOFOCUS_REQUEST_GRANTED, audio.requestAudioFocus(music))
        speak()
        screen.waitFor("the music pauses") { changes.lastOrNull() == AudioManager.AUDIOFOCUS_LOSS_TRANSIENT }
        val before = screen.view()!!
        endPageProcess(before)
        screen.waitFor("the music goes on") { changes.last() == AudioManager.AUDIOFOCUS_GAIN }
        screen.waitFor("a new page") { screen.view().let { it != null && it !== before } }
        assertFalse("the screen may go dark again", screen.view()!!.keepScreenOn)
    }

    // --- Learning a handwriting

    @Test
    fun learningKeepsTheScreenOnAndSurvivesHome() {
        startLearning { picture("a.jpg") }
        val before = screen.activity()
        device.pressHome()
        Thread.sleep(3000)
        assertTrue("learning was stopped", engine.learning != null)
        screen.start()
        assertTrue("the screen was made anew", before === screen.activity())
        assertTrue("the screen may go dark", screen.view()!!.keepScreenOn)
        engine.showProgress(0.5)
        screen.waitFor("the progress is shown") { screen.js("document.querySelector('#learning-step progress').value") == 0.5 }
        assertTrue("the screen may go dark", screen.view()!!.keepScreenOn)
        engine.failLearning()
        screen.waitFor("the screen may go dark again") { !screen.view()!!.keepScreenOn }
    }

    @Test
    fun cancelledLearningKeepsThePhotoForAnotherTry() {
        startLearning { picture("large.jpg", LARGE_WIDTH, LARGE_HEIGHT) }
        screen.tap("#cancel-learning")
        screen.waitFor("the screen may go dark again") { engine.learning == null && !screen.view()!!.keepScreenOn }
        Thread.sleep(1000)
        assertEquals("the copy for the page", 1, photoCopies().size)
        screen.tap("#learn")
        screen.waitFor("learning again") { engine.learning != null && screen.view()!!.keepScreenOn }
    }

    // --- What is kept

    @Test
    fun writesWithHandwriting() {
        screen.start()
        screen.openBackup("made.murmurink") // test_app.py puts it there
        screen.insert("سلام")
        screen.waitFor("the word is in ink") { screen.js(INK) == 1 }
        Thread.sleep(1000) // the page stores its text twice a second
        device.pressHome()
        Thread.sleep(2000)
    }

    @Test
    fun writesAndIsKilledAtOnce() {
        screen.start()
        write("kept words")
        Thread.sleep(6000) // and the WebView writes it to the disk within five seconds
    }

    @Test
    fun hasTheTextAgain() {
        screen.start()
        screen.waitFor("the text is back") { screen.text() == "kept words" }
    }

    @Test
    fun hasTheHandwritingAgain() {
        screen.start()
        assertEquals("سلام", screen.text())
        assertEquals("made", screen.js("document.getElementById('hand-name').textContent"))
        screen.waitFor("the word is in ink") { screen.js(INK) == 1 }
    }

    @Test
    fun thePageComesBackAfterItsProcessDied() {
        screen.start()
        write("kept words")
        Thread.sleep(1000)
        val before = screen.view()!!
        endPageProcess(before)
        screen.waitFor("a new page") { screen.view().let { it != null && it !== before } }
        screen.waitFor("the text is back") { screen.text() == "kept words" }
    }

    // --- The screen

    @Test
    fun backClosesTheMenuBeforeLeaving() {
        screen.start()
        screen.tap("#open-more")
        screen.waitFor("the menu is open") { screen.js(IS_MENU_OPEN) == true }
        device.pressBack()
        screen.waitFor("the menu is closed") { screen.js(IS_MENU_OPEN) == false }
        assertEquals(screen.app.packageName, device.currentPackageName)
        val before = screen.activity()
        device.pressBack()
        assertTrue("the app is left", device.wait(Until.gone(By.pkg(screen.app.packageName)), 10_000))
        assertTrue("the page waits", before === screen.activity())
    }

    @Test
    fun theKeyboardHidesNoLine() {
        screen.start()
        screen.tap("#writing")
        screen.waitFor("the keyboard is there") { keyboardHeight() > 200 }
        repeat(14) { screen.type("word\n") }
        screen.type("last")
        device.waitForIdle()
        val last = "[...document.querySelectorAll('#writing .word')].at(-1).getBoundingClientRect()"
        screen.waitFor("the last line is written") { screen.text().endsWith("last") }
        Thread.sleep(500)
        val bottom = screen.onScreen(0.0, (screen.js("$last.bottom") as Number).toDouble()).y
        assertTrue("$bottom is under the keyboard", bottom <= device.displayHeight - keyboardHeight())
        val top = (screen.js("$last.top - document.getElementById('sheet').getBoundingClientRect().top") as Number).toDouble()
        assertTrue("the last line is above the sheet", top >= 0)
    }

    @Test
    fun nothingLiesUnderTheBars() {
        screen.start()
        val view = screen.view()!!
        val bars = ViewCompat.getRootWindowInsets(view.rootView)!!
            .getInsets(WindowInsetsCompat.Type.systemBars() or WindowInsetsCompat.Type.displayCutout())
        val place = Rect().also { view.getGlobalVisibleRect(it) }
        assertTrue("$bars and $place", place.top >= bars.top && place.bottom <= device.displayHeight - bars.bottom && bars.top > 0)
    }

    // --- Files

    @Test
    fun choosesPhotos() {
        screen.start()
        // A GIF stands for all kinds that the page cannot read but Android can, HEIC above all.
        val photos = listOf(picture("a.jpg"), OtherApps.file("b.gif").apply { writeBytes(Base64.decode(SMALL_GIF, Base64.DEFAULT)) })
        val others = OtherApps { Intent().apply { clipData = clipOf(photos.map(OtherApps::addressOf)) } }
        openPhotoChooser()
        touch(By.text(screen.app.getString(R.string.choose_photos)))
        screen.waitFor("two pages") { screen.js(PAGES) == 2 }
        screen.waitFor("both can be seen") { screen.js("[...document.querySelectorAll('#pages img')].every((one) => one.naturalWidth > 0)") == true }
        assertEquals(1, others.asked.size)
    }

    @Test
    fun shrinksLargePhotoAndDeletesItsCopy() {
        screen.start()
        choosePhoto(picture("large.jpg", LARGE_WIDTH, LARGE_HEIGHT))
        screen.waitFor("the photo can be seen, smaller") { screen.js("document.querySelector('#pages img').naturalWidth") == 4000 }
        assertEquals(1, photoCopies().size)
        screen.tap("#pages .page-head button")
        screen.waitFor("the copy is deleted") { photoCopies().isEmpty() }
    }

    @Test
    fun choosingNothingCanBeRepeated() {
        screen.start()
        openPhotoChooser()
        device.pressBack()
        device.wait(Until.gone(By.text(screen.app.getString(R.string.take_photo))), 5000)
        screen.tap("label[for=photos]")
        find(By.text(screen.app.getString(R.string.take_photo)))
    }

    @Test
    fun takesPhoto() {
        screen.start()
        OtherApps { wish ->
            val place = IntentCompat.getParcelableExtra(wish, MediaStore.EXTRA_OUTPUT, Uri::class.java)!!
            screen.app.contentResolver.openOutputStream(place)!!.use { to -> picture("shot.jpg").inputStream().use { it.copyTo(to) } }
            Intent()
        }
        openPhotoChooser()
        touch(By.text(screen.app.getString(R.string.take_photo)))
        screen.waitFor("one page") { screen.js(PAGES) == 1 }
    }

    @Test
    fun savesThePictureWhereTheUserWants() {
        val place = OtherApps.file("saved.png")
        val others = OtherApps { Intent().setData(OtherApps.addressOf(place)) }
        screen.start()
        place.parentFile!!.mkdirs()
        place.writeText("what was there before, and is longer than nothing")
        write("picture")
        pressSavePicture()
        screen.waitFor("a picture") { BitmapFactory.decodeFile(place.path) != null }
        assertEquals("murmurink.png", others.asked.single().getStringExtra(Intent.EXTRA_TITLE))
    }

    @Test
    fun savingCanBeCancelled() {
        val others = OtherApps { null }
        screen.start()
        write("picture")
        pressSavePicture()
        screen.waitFor("the question") { others.asked.size == 1 }
        Thread.sleep(1000)
        assertEquals("no complaint", false, screen.js("document.getElementById('message').classList.contains('problem-text')"))
        pressSavePicture()
        screen.waitFor("the question again") { others.asked.size == 2 }
    }

    @Test
    fun secondSaveIsRefusedAndTheFirstGoesOn() {
        val place = OtherApps.file("saved.png")
        val others = OtherApps { Intent().setData(OtherApps.addressOf(place)) }
        screen.start()
        place.parentFile!!.mkdirs()
        screen.js("{ window.answers = []; khattApp.addEventListener('message', ({ data }) => window.answers.push(JSON.parse(data))); 0 }")
        val answers = { screen.js("window.answers.map(({ id, type }) => id + ' ' + type).join(', ')") }
        askToSave(1, 2)
        screen.waitFor("two answers") { answers() == "2 cancelled, 1 saved" }
        assertEquals("one question", 1, others.asked.size)
        assertEquals("content 1", place.readText())
        askToSave(3)
        screen.waitFor("a third answer") { answers() == "2 cancelled, 1 saved, 3 saved" }
        assertEquals("content 3", place.readText())
    }

    // --- Privacy

    @Test
    fun hasNoWayOut() {
        val about = screen.app.packageManager.getPackageInfo(screen.app.packageName, GET_PERMISSIONS)
        assertFalse(about.requestedPermissions!!.contains("android.permission.INTERNET"))
        assertEquals("backups", 0, about.applicationInfo!!.flags and ApplicationInfo.FLAG_ALLOW_BACKUP)
        screen.start()
        assertTrue(screen.promised("fetch('https://example.org/')").toString().startsWith("failed"))
        assertEquals("missing files are missing", 404, screen.promised("(await fetch('/static/nothing.js')).status"))
    }

    @Test
    fun linksOpenOutside() {
        screen.start()
        val outside = OtherApps { null }
        screen.js("{ const link = document.createElement('a'); link.id = 'test-link'; link.href = 'https://example.org/'; link.target = '_blank'; " +
            "link.textContent = 'a link'; link.style = 'position: fixed; inset: 200px 50px auto; z-index: 9; font-size: 40px'; document.body.append(link); 0 }")
        screen.tap("#test-link")
        screen.waitFor("the link is opened") { outside.asked.size == 1 }
        assertEquals(PAGE, screen.js("location.href"))
    }

    @Test
    fun copies() {
        screen.start()
        write("copied words")
        screen.js("document.getElementById('copy').disabled = false; navigator.clipboard.writeText = ((real) => (text) => real.call(navigator.clipboard, text).then(() => window.copied = 'yes', (e) => { window.copied = String(e); throw e; }))(navigator.clipboard.writeText); 0")
        screen.tap("#copy")
        screen.waitFor("an answer") { screen.js("window.copied") != null }
        assertEquals("yes", screen.js("window.copied"))
    }

    // --- Help

    private fun speak() {
        screen.start()
        screen.tap("#speak")
        screen.waitFor("the app listens") { screen.speakState() == "listening" }
    }

    private fun stop() {
        screen.tap("#speak")
        screen.waitFor("the recording has ended") { screen.speakState() == "idle" }
    }

    private fun waitForWords(count: Int) = screen.waitFor("$count words") { screen.text().split(" ").count { it.isNotEmpty() } >= count }

    private fun write(text: String) {
        screen.tap("#writing")
        screen.waitFor("the text field") { screen.js("document.activeElement.tagName") == "TEXTAREA" }
        screen.type(text)
        screen.waitFor("the words are written") { screen.text() == text }
    }

    private fun refuse() {
        screen.tap("#speak")
        answer(DENY)
    }

    // Not through Android's setting, which belongs to the phone's owner.
    private fun turn(orientation: Int) = screen.activity()!!.let { it.runOnUiThread { it.requestedOrientation = orientation } }

    private fun openPhotoChooser() {
        screen.js("document.getElementById('hand-menu').showPopover(); document.getElementById('add').click(); 0")
        screen.tap("label[for=photos]")
        find(By.text(screen.app.getString(R.string.take_photo)))
    }

    private fun pressSavePicture() {
        screen.tap("#open-more")
        screen.tap("#save-picture")
    }

    // Without the page's buttons, because the messages must come faster than a finger.
    private fun askToSave(vararg ids: Int) = screen.js(
        "for (const id of ${ids.toList()}) khattApp.postMessage(JSON.stringify({ type: 'save', id, name: 'one.png', data: btoa('content ' + id) })); 0",
    )

    private fun choosePhoto(photo: File) {
        OtherApps { Intent().apply { clipData = clipOf(listOf(OtherApps.addressOf(photo))) } }
        openPhotoChooser()
        touch(By.text(screen.app.getString(R.string.choose_photos)))
        screen.waitFor("one page") { screen.js(PAGES) == 1 }
    }

    // The photo is made after the start, because the app deletes old ones then.
    private fun startLearning(photo: () -> File) {
        screen.start()
        choosePhoto(photo())
        screen.tap("#learn")
        screen.waitFor("the handwriting is learned") { ::engine.isInitialized && engine.learning != null }
        screen.waitFor("the screen stays on") { screen.view()!!.keepScreenOn }
    }

    /** The photos that the app itself has made for the page. */
    private fun photoCopies() = OtherApps.file("large.jpg").parentFile!!.listFiles()!!.filter { it.name != "large.jpg" }

    private fun endPageProcess(view: WebView) =
        InstrumentationRegistry.getInstrumentation().runOnMainSync { WebViewCompat.getWebViewRenderProcess(view)!!.terminate() }

    private fun picture(name: String, width: Int = 900, height: Int = 1200): File {
        val file = OtherApps.file(name)
        val page = Bitmap.createBitmap(width, height, Bitmap.Config.RGB_565).apply { eraseColor(Color.LTGRAY) }
        file.outputStream().use { page.compress(Bitmap.CompressFormat.JPEG, 90, it) }
        return file
    }

    private fun clipOf(addresses: List<Uri>) = ClipData.newRawUri("photos", addresses.first()).apply {
        addresses.drop(1).forEach { addItem(ClipData.Item(it)) }
    }

    private fun keyboardHeight(): Int {
        val insets = ViewCompat.getRootWindowInsets(screen.view()!!.rootView) ?: return 0
        return insets.getInsets(WindowInsetsCompat.Type.ime()).bottom
    }

    private fun find(what: BySelector) = device.wait(Until.findObject(what), 20_000) ?: throw AssertionError("Not on the screen: $what")

    private fun touch(what: BySelector) = try {
        find(what).click()
    } catch (_: StaleObjectException) { // a dialog that was still moving into its place
        find(what).click()
    }

    /** Android's question ignores a touch that comes while it is still opening, so touches until it is gone. */
    private fun answer(what: BySelector) {
        find(what)
        screen.waitFor("Android's question is gone") {
            try {
                device.findObject(what)?.click()
            } catch (_: StaleObjectException) { // it is moving
            }
            device.wait(Until.gone(what), 1500) == true
        }
    }

    private fun button(text: String) = By.text(Pattern.compile(text, Pattern.CASE_INSENSITIVE)).clickable(true)

    private companion object {
        val ALLOW: BySelector = By.res(Pattern.compile(".*:id/permission_allow_foreground_only_button"))
        val DENY: BySelector = By.res(Pattern.compile(".*:id/permission_deny(_and_dont_ask_again)?_button"))
        val OPEN_SETTINGS: Pattern = Pattern.compile("open settings", Pattern.CASE_INSENSITIVE)
        const val INK = "document.querySelectorAll('#writing .word img').length"
        const val PAGES = "document.querySelectorAll('#pages li').length"
        const val LARGE_WIDTH = 9200 // together 63 megapixels, more than the page takes
        const val LARGE_HEIGHT = 6900
        const val SMALL_GIF = "R0lGODlhAQABAIAAAAAAAP///ywAAAAAAQABAAACAUwAOw=="
        const val IS_MENU_OPEN = "Boolean(document.querySelector(':popover-open'))"
    }
}
