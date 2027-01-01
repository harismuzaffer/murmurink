package xyz.murmurink.app

import android.content.res.AssetManager
import android.net.Uri
import android.webkit.WebResourceResponse
import java.io.FileNotFoundException

const val ORIGIN = "https://appassets.androidplatform.net"
const val PAGE = "$ORIGIN/"

/** Answers the page's requests from the app's own files, with the addresses and headers of murmurink/server/app.py. */
class PageFiles(private val assets: AssetManager) {

    /** The answer to a request, or null if it is not for this app's own origin. */
    fun answer(address: Uri): WebResourceResponse? {
        if ("${address.scheme}://${address.authority}" != ORIGIN) return null
        val path = address.path.orEmpty()
        val file = when {
            path == "/" -> "index.html"
            path.startsWith("/static/") -> path.removePrefix("/static/")
            else -> return missing()
        }
        return try {
            WebResourceResponse(typeOf(file), "utf-8", 200, "OK", HEADERS, assets.open("web/$file"))
        } catch (_: FileNotFoundException) {
            missing()
        }
    }

    private fun missing() = WebResourceResponse("text/plain", "utf-8", 404, "Not Found", HEADERS, null)

    private fun typeOf(file: String) = when (file.substringAfterLast('.')) {
        "html" -> "text/html"
        "css" -> "text/css"
        "js" -> "text/javascript"
        "json" -> "application/json"
        "svg" -> "image/svg+xml"
        "woff2" -> "font/woff2"
        "wasm" -> "application/wasm"
        else -> "application/octet-stream"
    }

    private companion object {
        // The same as HEADERS in murmurink/server/app.py.
        val HEADERS = mapOf(
            "Content-Security-Policy" to "default-src 'self'; img-src 'self' blob: data:; object-src 'none'; " +
                "base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
            "X-Content-Type-Options" to "nosniff",
            "Referrer-Policy" to "no-referrer",
            "Cross-Origin-Resource-Policy" to "same-origin",
            "Cache-Control" to "no-store", // the files are in the app, and an update must show at once
        )
    }
}
