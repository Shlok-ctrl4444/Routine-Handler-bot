package app.kronos

import android.annotation.SuppressLint
import android.content.Intent
import android.graphics.Color
import android.net.Uri
import android.os.Handler
import android.os.Looper
import android.util.Log
import android.view.ViewGroup
import android.webkit.ConsoleMessage
import android.webkit.JavascriptInterface
import android.webkit.RenderProcessGoneDetail
import android.webkit.WebChromeClient
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import android.webkit.WebView
import android.webkit.WebViewClient
import android.app.Activity
import androidx.webkit.WebViewAssetLoader
import org.json.JSONObject

/** One web page inside the app: the chat, or the pop-up. It is the laptop's page with frontend/src/phone/phone.ts talking to this. */
@SuppressLint("SetJavaScriptEnabled")
class Page(private val activity: Activity, val name: String, private val ask: (String) -> Unit) {
    val view = WebView(activity)
    private val waiting = ArrayList<String>() // until the page can take them
    private var ready = false
    private var closed = false
    private val screen = Handler(Looper.getMainLooper())

    init {
        val files = WebViewAssetLoader.Builder().addPathHandler("/", WebViewAssetLoader.AssetsPathHandler(activity)).build()
        view.setBackgroundColor(Color.TRANSPARENT)
        view.settings.javaScriptEnabled = true
        view.settings.mediaPlaybackRequiresUserGesture = false
        view.settings.domStorageEnabled = true // keeps the lock's code
        view.settings.allowFileAccess = false
        view.settings.allowContentAccess = false
        view.webViewClient = object : WebViewClient() {
            override fun shouldInterceptRequest(view: WebView, request: WebResourceRequest): WebResourceResponse? = files.shouldInterceptRequest(request.url)

            // Links open in the browser. Nothing from the internet is ever shown in here, because this page can use the bridge below.
            override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest): Boolean {
                if (request.url.host == HOST) return false
                if (request.url.scheme == "https") runCatching { activity.startActivity(Intent(Intent.ACTION_VIEW, request.url)) }
                return true
            }

            override fun onRenderProcessGone(view: WebView, detail: RenderProcessGoneDetail): Boolean {
                // Either Android took the page's memory, or this phone can't draw the 3D character. So try once more without him.
                if (plain) activity.finish() else {
                    plain = true
                    activity.recreate()
                }
                return true
            }
        }
        view.webChromeClient = object : WebChromeClient() {
            override fun onConsoleMessage(message: ConsoleMessage): Boolean {
                if (message.messageLevel() == ConsoleMessage.MessageLevel.ERROR) Log.w(Engine.TAG, "Page: ${message.message()} (${message.lineNumber()})")
                return true
            }
        }
        view.addJavascriptInterface(Bridge(), "KronosPhone")
        Engine.open(this)
        view.loadUrl(Uri.parse("https://$HOST/page/index.html").buildUpon().apply { if (name == Engine.POPUP) appendQueryParameter("popup", "1"); if (plain) appendQueryParameter("plain", "1") }.build().toString())
    }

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
            if (name !in setOf("wake", "locked", "aloud")) return@onScreen
            Engine.settings.set(name, on)
            if (name == "wake") WakeService.match(activity)
            if (name == "aloud") Engine.open(this@Page)
            Engine.tellPages()
        }

        @JavascriptInterface fun ask(what: String) = onScreen { this@Page.ask(what) }
        @JavascriptInterface fun openApp() = onScreen { this@Page.ask("app") }
        @JavascriptInterface fun close() = onScreen { activity.finish() }

        private fun onScreen(task: () -> Unit) { activity.runOnUiThread { if (!activity.isDestroyed) task() } }
    }

    private companion object {
        const val HOST = "appassets.androidplatform.net"

        /** Until the app is started again. */
        var plain = false
    }
}
