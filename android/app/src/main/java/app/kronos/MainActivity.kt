package app.kronos

import android.Manifest
import android.annotation.SuppressLint
import android.app.Activity
import android.app.KeyguardManager
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.provider.Settings.ACTION_APPLICATION_DETAILS_SETTINGS
import android.provider.Settings.ACTION_APP_NOTIFICATION_SETTINGS
import android.provider.Settings.ACTION_MANAGE_OVERLAY_PERMISSION
import android.provider.Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS
import android.provider.Settings.ACTION_REQUEST_SCHEDULE_EXACT_ALARM
import android.provider.Settings.EXTRA_APP_PACKAGE
import android.view.ViewGroup.LayoutParams.MATCH_PARENT
import android.view.WindowInsets
import android.widget.FrameLayout
import java.io.File

/** The full app: chat, routine and settings. */
class MainActivity : Activity() {
    private lateinit var page: Page

    override fun onCreate(state: Bundle?) {
        super.onCreate(state)
        Page.fresh(state)
        page = Page(this, Engine.MAIN, ::ask)
        val frame = FrameLayout(this)
        frame.addView(page.view, FrameLayout.LayoutParams(MATCH_PARENT, MATCH_PARENT))
        // From Android 15 the app is drawn behind the system's bars and the keyboard, so it has to leave room itself.
        frame.setOnApplyWindowInsetsListener { view, insets ->
            if (Build.VERSION.SDK_INT >= 30) {
                val bars = insets.getInsets(WindowInsets.Type.systemBars() or WindowInsets.Type.ime() or WindowInsets.Type.displayCutout())
                view.setPadding(bars.left, bars.top, bars.right, bars.bottom)
                WindowInsets.CONSUMED
            } else insets
        }
        frame.setBackgroundColor(getColor(R.color.night))
        setContentView(frame)
    }

    override fun onResume() {
        super.onResume()
        visible = true
        page.view.onResume()
        Engine.show(Engine.MAIN, true)
        WakeService.match(this)
        getSystemService(android.app.NotificationManager::class.java).cancel(WakeService.RESUME_ID)
        Engine.tellPages() // the user may be back from Android's settings
    }

    override fun onPause() {
        visible = false
        Engine.ears.speaking = false
        page.view.onPause()
        Engine.show(Engine.MAIN, false)
        if (!Engine.settings.listens) Engine.ears.finish(cancel = true)
        super.onPause()
    }

    override fun onDestroy() {
        page.close()
        super.onDestroy()
    }

    @SuppressLint("BatteryLife") // the listening stops within minutes without it, and the user asked for the listening
    private fun ask(what: String) {
        val app = Uri.parse("package:$packageName")
        if (what.startsWith("save ")) {
            val new = Intent(Intent.ACTION_CREATE_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE).setType("text/csv").putExtra(Intent.EXTRA_TITLE, what.drop(5))
            if (runCatching { startActivityForResult(new, 7) }.isFailure) page.saveIn(null)
        }
        when (what) {
            "microphone" -> requestPermissions(arrayOf(Manifest.permission.RECORD_AUDIO), 1)
            "overlay" -> go(Intent(ACTION_MANAGE_OVERLAY_PERMISSION, app))
            "notifications" -> when {
                !Engine.settings.alarms && Build.VERSION.SDK_INT >= 31 -> go(Intent(ACTION_REQUEST_SCHEDULE_EXACT_ALARM, app))
                Build.VERSION.SDK_INT >= 33 -> requestPermissions(arrayOf(Manifest.permission.POST_NOTIFICATIONS), 2)
                else -> go(Intent(ACTION_APP_NOTIFICATION_SETTINGS).putExtra(EXTRA_APP_PACKAGE, packageName))
            }
            "battery" -> go(Intent(ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS, app))
            "contacts" -> requestPermissions(arrayOf(Manifest.permission.READ_CONTACTS), 4)
            "voice" -> go(Intent("com.android.settings.TTS_SETTINGS"))
            "teach" -> Engine.ears.teach(Ears.KRONOS)
            "teach_appolo" -> Engine.ears.teach(Ears.APPOLO)
            "forget" -> { Engine.settings.teach(Ears.KRONOS, emptyList()); Engine.note = "Forgotten." }
            "forget_appolo" -> { Engine.settings.teach(Ears.APPOLO, emptyList()); Engine.note = "Forgotten." }
            "character" -> { Page.retry(); recreate() }
            "unlock" -> {
                @Suppress("DEPRECATION") // the replacement needs Android 11
                val confirm = getSystemService(KeyguardManager::class.java).createConfirmDeviceCredentialIntent("Open Kronos", null)
                if (confirm != null) startActivityForResult(confirm, 5)
            }
            "file" -> if (runCatching { startActivityForResult(Intent(Intent.ACTION_OPEN_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE).setType("*/*"), 6) }.isFailure) page.chose(null)
            "import" -> startActivityForResult(Intent(Intent.ACTION_OPEN_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE).setType("*/*"), 3)
        }
    }

    private fun go(intent: Intent) {
        if (runCatching { startActivity(intent) }.isFailure) runCatching { startActivity(Intent(ACTION_APPLICATION_DETAILS_SETTINGS, Uri.parse("package:$packageName"))) }
    }

    override fun onRequestPermissionsResult(code: Int, permissions: Array<out String>, results: IntArray) {
        super.onRequestPermissionsResult(code, permissions, results)
        // After a second no, Android stops asking and only its settings help.
        if (permissions.isNotEmpty() && results.firstOrNull() != 0 && !shouldShowRequestPermissionRationale(permissions[0])) go(Intent(ACTION_APPLICATION_DETAILS_SETTINGS, Uri.parse("package:$packageName")))
        WakeService.match(this)
        Engine.tellPages()
    }

    @Deprecated("Deprecated in Java")
    override fun onActivityResult(code: Int, result: Int, data: Intent?) {
        super.onActivityResult(code, result, data)
        if (code == 6) page.chose(data?.data?.takeIf { result == RESULT_OK })
        if (code == 7) page.saveIn(data?.data?.takeIf { result == RESULT_OK })
        if (code == 5 && result == RESULT_OK) page.tell("unlocked", "")
        val file = data?.data?.takeIf { code == 3 && result == RESULT_OK } ?: return
        Engine.note = "Reading it..."
        Engine.run {
            val copy = File(cacheDir, "backup.db")
            contentResolver.openInputStream(file)!!.use { from -> copy.outputStream().use { from.copyTo(it) } }
            Engine.restore(copy, page)
        }
    }

    companion object {
        /** Whether the user is looking at it, so "Hey Kronos" needs no pop-up. */
        @Volatile var visible = false
            private set
    }
}
