package xyz.murmurink.app

import androidx.test.ext.junit.runners.AndroidJUnit4
import org.junit.Test
import org.junit.runner.RunWith

/**
 * Whether this phone's WebView compiles JavaScript. Some WebViews can switch that off for safety, and then drawing is much
 * slower. Takes about 20 seconds; the numbers are in told.txt, and nothing is judged here.
 */
@RunWith(AndroidJUnit4::class)
class PageSpeed {
    private val screen = Screen()

    @Test
    fun measures() {
        screen.start()
        screen.tell("browser: ${screen.js("navigator.userAgent")}")
        repeat(3) { screen.tell("loop of 30 million steps: ${screen.js(LOOP)} ms") }
        screen.openBackup("made.murmurink")
        screen.tap("#writing")
        screen.waitFor("the text field") { screen.js("document.activeElement.tagName") == "TEXTAREA" }
        repeat(2) { round -> // the first also gets the handwriting ready
            screen.tell("20 words in ink, round ${round + 1}: ${draw(WORDS.drop(round * 20).take(20))} ms")
        }
    }

    // From the moment the words are there until the last one is shown in ink.
    private fun draw(words: List<String>): Any? {
        screen.js(
            """
            {
              window.testDrawn = null;
              const wanted = document.querySelectorAll('#writing .word img').length + ${words.size};
              const began = performance.now();
              const look = () => {
                if (document.querySelectorAll('#writing .word img').length < wanted) requestAnimationFrame(look);
                else window.testDrawn = Math.round(performance.now() - began);
              };
              document.execCommand('insertText', false, '${words.joinToString(" ")} ');
              look();
              0
            }
            """,
        )
        screen.waitFor("20 words in ink", 60_000) { screen.js("window.testDrawn") != null }
        return screen.js("window.testDrawn")
    }

    private companion object {
        const val LOOP = "(() => { const began = performance.now(); let x = 1; for (let i = 0; i < 3e7; i++) x = (x * 31 + i) | 0; return Math.round(performance.now() - began) + (x === 0.5 ? 1 : 0) })()"
        val WORDS = ("محمد سلام كتاب بيت على الشمس يكتب صديق جميل ثم نحن في ينتظر مدرسة تفاحة قلم ورقة باب نافذة طريق " +
            "مدينة شجرة ماء سماء قمر نجمة بحر جبل نهر طعام خبز حليب صباح مساء ليلة سؤال جواب درس لغة كلمة").split(" ")
    }
}
