package app.kronos

import android.annotation.SuppressLint
import android.content.Intent
import android.graphics.Color
import android.net.Uri
import android.os.Handler
import android.os.Bundle
import android.os.Looper
import android.os.SystemClock
import android.util.Log
import android.view.ViewGroup
import android.webkit.ConsoleMessage
import android.webkit.JavascriptInterface
import android.webkit.RenderProcessGoneDetail
import android.webkit.ValueCallback
import android.webkit.WebChromeClient
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.Toast
import android.app.Activity
import androidx.webkit.WebViewAssetLoader
import org.json.JSONObject
import java.io.ByteArrayInputStream

/** One web page inside the app: the chat, or the pop-up. It is the laptop's page with frontend/src/phone/phone.ts talking to this. */
@SuppressLint("SetJavaScriptEnabled")
class Page(private val activity: Activity, val name: String, private val ask: (String) -> Unit, who: String = Ears.KRONOS) {
    val view = WebView(activity)
    private val waiting = ArrayList<String>() // until the page can take them
    private var ready = false
    private var closed = false
    private var chosen: ValueCallback<Array<Uri>>? = null // waits for the file that the page asked for
    private var unsaved: String? = null // waits for the place to save it in
    private val screen = Handler(Looper.getMainLooper())
    private val opened = SystemClock.elapsedRealtime()

    init {
        val files = WebViewAssetLoader.Builder().addPathHandler("/", WebViewAssetLoader.AssetsPathHandler(activity)).build()
        view.setBackgroundColor(Color.TRANSPARENT)
        view.settings.javaScriptEnabled = true
        view.settings.mediaPlaybackRequiresUserGesture = false
        view.settings.domStorageEnabled = true // keeps the lock's code
        view.settings.allowFileAccess = false
        view.settings.allowContentAccess = false
        view.webViewClient = object : WebViewClient() {
            override fun shouldInterceptRequest(view: WebView, request: WebResourceRequest): WebResourceResponse? =
                if (request.url.host == HOST && request.url.path == "/outside") outside(request.url) else files.shouldInterceptRequest(request.url)

            // Links open in the browser. Nothing from the internet is ever shown in here, because this page can use the bridge below.
            override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest): Boolean {
                if (request.url.host == HOST) return false
                if (request.url.scheme == "https") runCatching { activity.startActivity(Intent(Intent.ACTION_VIEW, request.url)) }
                return true
            }

            override fun onRenderProcessGone(view: WebView, detail: RenderProcessGoneDetail): Boolean {
                // After a while it is Android that took the page's memory, so it simply loads again. Soon after opening, this phone can't draw the 3D
                // character, so it tries without.
                val tooMuch = detail.didCrash() || SystemClock.elapsedRealtime() - opened < 20_000
                if (plain) activity.finish() else {
                    plain = tooMuch
                    activity.recreate()
                }
                return true
            }
        }
        view.webChromeClient = object : WebChromeClient() {
            override fun onShowFileChooser(view: WebView, answer: ValueCallback<Array<Uri>>, wish: FileChooserParams): Boolean {
                chosen?.onReceiveValue(null)
                chosen = answer
                ask("file")
                return true
            }

            override fun onConsoleMessage(message: ConsoleMessage): Boolean {
                if (message.messageLevel() == ConsoleMessage.MessageLevel.ERROR) Log.w(Engine.TAG, "Page: ${message.message()} (${message.lineNumber()})")
                return true
            }
        }
        view.addJavascriptInterface(Bridge(), "KronosPhone")
        Engine.open(this)
        view.loadUrl(Uri.parse("https://$HOST/page/index.html").buildUpon().apply { if (name == Engine.POPUP) appendQueryParameter("popup", "1").appendQueryParameter("who", who); if (plain) appendQueryParameter("plain", "1") }.build().toString())
    }

    /** Prices for QUANT. The page can't read other sites itself. Called on a thread of the browser's. */
    private fun outside(asked: Uri): WebResourceResponse {
        val (status, body) = runCatching { Engine.outside(asked.getQueryParameter("url") ?: "") }.getOrElse {
            Log.w(Engine.TAG, "Reading prices failed", it)
            500 to ByteArray(0)
        }
        // Android doesn't take every status here, so it goes in a header.
        return WebResourceResponse("application/octet-stream", null, 200, "OK", mapOf("X-Status" to "$status", "Cache-Control" to "no-store"), ByteArrayInputStream(body))
    }

    /** The user chose a file for the page to read, or none. */
    fun chose(file: Uri?) {
        chosen?.onReceiveValue(file?.let { arrayOf(it) })
        chosen = null
    }

    /** The user chose where to save the page's file, or changed their mind. */
    fun saveIn(place: Uri?) {
        val text = unsaved ?: return
        unsaved = null
        if (place == null) return
        val files = activity.applicationContext.contentResolver
        Engine.run {
            val saved = runCatching { files.openOutputStream(place, "wt")!!.use { it.write(text.toByteArray()) } }.isSuccess
            onScreen { Toast.makeText(activity, if (saved) "Saved." else "I couldn't save it there.", Toast.LENGTH_SHORT).show() }
        }
    }

    private fun onScreen(task: () -> Unit) { activity.runOnUiThread { if (!activity.isDestroyed) task() } }

    /** From any thread. */
    fun tell(kind: String, value: String) {
        val script = "window.fromKronos?.('$kind', ${JSONObject.quote(value)})"
        screen.post {
            if (closed) return@post
            if (ready) view.evaluateJavascript(script, null) else waiting.add(script)
        }
    }

    /** On the main thread, when the screen goes away. */
    fun close() {
        closed = true
        Engine.close(this)
        (view.parent as? ViewGroup)?.removeView(view)
        view.destroy()
    }

    @Suppress("unused")
    private inner class Bridge {
        @JavascriptInterface
        fun ready() {
            screen.post {
                if (closed) return@post
                ready = true
                for (script in waiting) view.evaluateJavascript(script, null)
                waiting.clear()
            }
        }

        @JavascriptInterface fun post(text: String) = Engine.receive(name, text)
        @JavascriptInterface fun listen() = if (Engine.settings.microphone) Engine.ears.command(name) else onScreen { ask("microphone") }
        @JavascriptInterface fun stopListening() = Engine.ears.finish()
        @JavascriptInterface fun playing(on: Boolean) { Engine.ears.speaking = on }
        @JavascriptInterface fun state(): String = Engine.settings.state(Engine.note)

        @JavascriptInterface
        fun set(name: String, on: Boolean) = onScreen {
            if (name !in setOf("wake", "wake_appolo", "locked", "aloud")) return@onScreen
            Engine.settings.set(name, on)
            if (name.startsWith("wake")) WakeService.match(activity)
            if (name == "aloud") Engine.open(this@Page)
            Engine.tellPages()
        }

        @JavascriptInterface fun torch(on: Boolean) { Engine.torch(on) }
        @JavascriptInterface fun ask(what: String) = onScreen { this@Page.ask(what) }
        @JavascriptInterface fun openApp() = onScreen { this@Page.ask("app") }
        @JavascriptInterface fun close() = onScreen { activity.finish() }

        @JavascriptInterface
        fun save(name: String, text: String) = onScreen {
            unsaved = text
            this@Page.ask("save $name")
        }
    }

    companion object {
        private const val HOST = "appassets.androidplatform.net"

        /** Without the 3D character, until the screen is opened anew. The app itself keeps running for the names, so that is not enough to try him again. */
        private var plain = false

        /** The user wants to try the character again. */
        fun retry() { plain = false }

        /** Called as a screen is made. It has a saved state when it is only made again. */
        fun fresh(state: Bundle?) { if (state == null) plain = false }
    }
}
