package xyz.murmurink.app

import android.content.Context
import android.content.pm.ApplicationInfo
import xyz.murmurink.engine.ModelPart
import xyz.murmurink.engine.NativeEngine

/** What the page talks to through `khattNative`. All calls return at once; replies may come from any thread. */
interface Engine {
    fun message(json: String)
    fun sound(pcm: ByteArray)
    fun close()
}

/** Makes the engine. Tests put a stand-in here. */
object Engines {
    var open: (Context, reply: (String) -> Unit) -> Engine = ::RealEngine
}

/** The native engine. It reads the models where they are, inside the app's own file. */
class RealEngine(context: Context, reply: (String) -> Unit) : Engine {
    private val lag = if (context.applicationInfo.flags and ApplicationInfo.FLAG_DEBUGGABLE != 0) Lag() else null
    private val native = NativeEngine(models(context)) { answer ->
        lag?.fromEngine(answer)
        reply(answer)
    }

    override fun message(json: String) {
        lag?.toEngine(json)
        native.message(json)
    }

    override fun sound(pcm: ByteArray) {
        lag?.sound(pcm.size)
        native.sound(pcm)
    }

    override fun close() = native.close()
}

// openFd works only for files that are stored uncompressed: noCompress in build.gradle.kts.
private fun models(context: Context): Map<String, ModelPart> =
    context.assets.list("models").orEmpty().associateWith { name ->
        context.assets.openFd("models/$name").use { ModelPart(context.applicationInfo.sourceDir, it.startOffset, it.length) }
    }
