package app.kronos

import android.app.Activity
import android.app.KeyguardManager
import android.content.Intent
import android.graphics.Color
import android.graphics.drawable.GradientDrawable
import android.media.AudioFocusRequest
import android.media.AudioManager
import android.os.Build
import android.os.Bundle
import android.view.Gravity
import android.view.ViewGroup.LayoutParams.MATCH_PARENT
import android.view.WindowManager.LayoutParams
import android.widget.FrameLayout
import android.widget.TextView
import java.lang.ref.WeakReference

/** Kronos or APPOLO over whatever app is open, after his name. */
class PopupActivity : Activity() {
    private lateinit var page: Page
    private val quiet = AudioFocusRequest.Builder(AudioManager.AUDIOFOCUS_GAIN_TRANSIENT).build()

    override fun onCreate(state: Bundle?) {
        super.onCreate(state)
        current = WeakReference(this)
        if (Build.VERSION.SDK_INT >= 27) {
            setShowWhenLocked(true)
            setTurnScreenOn(true)
        } else {
            @Suppress("DEPRECATION")
            window.addFlags(LayoutParams.FLAG_SHOW_WHEN_LOCKED or LayoutParams.FLAG_TURN_SCREEN_ON)
        }
        window.addFlags(LayoutParams.FLAG_KEEP_SCREEN_ON)
        setFinishOnTouchOutside(true)

        // Something to see at once, while the 3D character loads behind it.
        val corner = 24 * resources.displayMetrics.density
        val frame = FrameLayout(this).apply {
            background = GradientDrawable(GradientDrawable.Orientation.TOP_BOTTOM, intArrayOf(Color.parseColor("#12334A"), Color.parseColor("#06101A")))
                .apply { cornerRadii = floatArrayOf(corner, corner, corner, corner, 0f, 0f, 0f, 0f) }
            clipToOutline = true
        }
        frame.addView(TextView(this).apply { text = "I'm listening..."; textSize = 20f; setTextColor(Color.WHITE); gravity = Gravity.CENTER }, FrameLayout.LayoutParams(MATCH_PARENT, MATCH_PARENT))
        Page.fresh(state)
        page = Page(this, Engine.POPUP, ::ask, intent.getStringExtra("who") ?: Ears.KRONOS)
        frame.addView(page.view, FrameLayout.LayoutParams(MATCH_PARENT, MATCH_PARENT))
        setContentView(frame)
        window.setGravity(Gravity.BOTTOM)
        window.setLayout(MATCH_PARENT, resources.displayMetrics.heightPixels * 62 / 100)

        getSystemService(AudioManager::class.java).requestAudioFocus(quiet) // music stops while it talks
        if (intent.getBooleanExtra("listen", false)) { // it comes from a tap on the notification
            Engine.receive(Engine.POPUP, org.json.JSONObject().put("type", "companion").put("who", intent.getStringExtra("who") ?: Ears.KRONOS).toString())
            Engine.ears.command(Engine.POPUP)
        }
    }

    private fun ask(what: String) {
        if (what == "microphone" || what == "app") {
            val open = Intent(this, MainActivity::class.java)
            val lock = getSystemService(KeyguardManager::class.java)
            if (lock.isKeyguardLocked) lock.requestDismissKeyguard(this, null)
            startActivity(open)
            finish()
        }
    }

    override fun onStop() {
        super.onStop()
        if (!isChangingConfigurations && !isFinishing && !getSystemService(KeyguardManager::class.java).isKeyguardLocked) finish()
    }

    override fun onDestroy() {
        Engine.ears.finish(cancel = true)
        Engine.ears.speaking = false
        getSystemService(AudioManager::class.java).abandonAudioFocusRequest(quiet)
        page.close()
        super.onDestroy()
    }

    companion object {
        private var current = WeakReference<PopupActivity>(null)

        /** On the main thread. */
        fun close() { current.get()?.finish() }
    }
}
