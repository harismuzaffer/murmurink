package xyz.murmurink.engine

import java.io.File
import kotlin.concurrent.thread

/** Where a model lies inside another file, as `AssetManager.openFd` tells for files that are stored uncompressed. */
data class ModelPart(val path: String, val offset: Long, val length: Long)

/**
 * Speech, harakat and learning as native code. The messages are those of web/engine/native-engine.js.
 *
 * The models are those that android/engine/build.py makes: in a folder, or by name inside the app's own file. [reply] gets every answer, on a thread of the
 * engine: pass it on to the main thread before touching the WebView. [message] and [sound] return at once.
 */
class NativeEngine private constructor(models: String, private val reply: (String) -> Unit) : AutoCloseable {
    constructor(models: File, reply: (String) -> Unit) : this(models.path, reply)

    constructor(models: Map<String, ModelPart>, reply: (String) -> Unit) :
        this(models.entries.joinToString("\n") { (name, part) -> "$name\t${part.path}\t${part.offset}\t${part.length}" }, reply)

    private var handle = open(models.toByteArray())

    init {
        check(handle != 0L) { "The engine did not start" }
        val mine = handle
        thread(name = "khatt-answers", isDaemon = true) {
            try {
                while (true) reply(String(next(mine) ?: break, Charsets.UTF_8))
            } finally {
                close() // also when `reply` throws, because nobody would fetch the answers any more
                free(mine)
            }
        }
    }

    @Synchronized
    fun message(json: String) {
        if (handle != 0L) message(handle, json.toByteArray())
    }

    /** What the page sent as an ArrayBuffer: 16-bit samples at 16 kHz, or a piece of a photo. */
    @Synchronized
    fun sound(pcm: ByteArray) {
        if (handle != 0L) sound(handle, pcm)
    }

    /** Ends the engine and gives its memory back. Later calls do nothing. */
    @Synchronized
    override fun close() {
        if (handle != 0L) end(handle)
        handle = 0
    }

    private companion object {
        init {
            System.loadLibrary("khatt_engine")
        }

        @JvmStatic external fun open(models: ByteArray): Long
        @JvmStatic external fun message(handle: Long, json: ByteArray)
        @JvmStatic external fun sound(handle: Long, bytes: ByteArray)
        @JvmStatic external fun next(handle: Long): ByteArray?
        @JvmStatic external fun end(handle: Long)
        @JvmStatic external fun free(handle: Long)
    }
}
