package app.kronos

import android.annotation.SuppressLint
import android.app.AlarmManager
import android.app.KeyguardManager
import android.app.Notification
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.util.Log
import com.chaquo.python.PyObject
import com.chaquo.python.Python
import com.chaquo.python.android.AndroidPlatform
import org.json.JSONObject
import java.io.File
import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.Executors

/** Runs the assistant, which is the same Python code as on the laptop (backend/phone.py). Its public methods below the line are called from there. */
@SuppressLint("StaticFieldLeak") // the application's context lives as long as this
object Engine {
    private lateinit var context: Context
    private lateinit var phone: PyObject
    private lateinit var keys: Keys
    lateinit var settings: Settings
        private set
    lateinit var ears: Ears
        private set
    private lateinit var speaker: Speaker
    private lateinit var device: Device
    private val work = Executors.newSingleThreadExecutor()
    private val pages = ConcurrentHashMap<String, Page>()

    /** Shown under the names on the phone page. */
    @Volatile var note = ""
        set(value) {
            field = value
            tellPages()
        }

    /** Whether the light is on, or null on a phone without one. */
    val torch: Boolean? get() = if (::device.isInitialized) device.torch else null
    fun torch(on: Boolean) = device.act(JSONObject().put("do", "torch").put("on", on).toString())

    fun start(app: Context) {
        context = app
        settings = Settings(app)
        keys = Keys(app)
        speaker = Speaker(app)
        device = Device(app)
        ears = Ears(app)
        run {
            if (!Python.isStarted()) Python.start(AndroidPlatform(app))
            phone = Python.getInstance().getModule("backend.phone").callAttr("Phone", File(app.filesDir, "data").path, this)
        }
    }

    /** One thing at a time, off the main thread. The first is loading the assistant, so the rest wait for that. */
    fun run(task: () -> Unit) {
        work.execute {
            try {
                task()
            } catch (error: Exception) {
                Log.e(TAG, "A task failed", error)
            }
        }
    }

    fun open(page: Page) {
        pages[page.name] = page
        run { phone.callAttr("open", page.name, page.name == POPUP || settings.on("aloud")) }
    }

    fun close(page: Page) {
        if (pages.remove(page.name, page)) run { if (!pages.containsKey(page.name)) phone.callAttr("close", page.name) }
    }

    fun receive(page: String, text: String) = run { phone.callAttr("receive", page, text) }
    fun show(page: String, visible: Boolean) = run { phone.callAttr("show", page, visible) }
    fun due() = run { phone.callAttr("due") }
    /** called is whose name was heard, or nothing. */
    fun understood(heard: String, called: String): String = phone.callAttr("understood", heard, called).toString()

    /** Reads an address for QUANT's calculations in the page. Python decides which ones are allowed. Blocks, so never on the main thread. */
    fun outside(url: String): Pair<Int, ByteArray> {
        val (status, body) = phone.callAttr("outside", url).asList()
        return status.toInt() to body.toJava(ByteArray::class.java)
    }

    fun restore(backup: File, page: Page) = run {
        val problem = phone.callAttr("restore", backup.path).toString()
        backup.delete()
        note = problem.ifEmpty { "Done. Your routine from the laptop is here now." }
        phone.callAttr("open", page.name, settings.on("aloud"))
    }

    fun tellPages() {
        for (page in pages.values) page.tell("phone", settings.state(note))
    }

    fun tellEars(state: String) {
        for (page in pages.values) page.tell("ears", state)
    }

    // ---------------------------------------------------------------- called from Python

    @Suppress("unused") fun send(page: String, text: String) { pages[page]?.tell("message", text) }
    @Suppress("unused") fun sound(page: String, sound: ByteArray) { pages[page]?.tell("sound", android.util.Base64.encodeToString(sound, android.util.Base64.NO_WRAP)) }
    @Suppress("unused") fun speak(text: String, who: String): ByteArray = speaker.speak(text, who)
    @Suppress("unused", "FunctionName") fun get_key(name: String): String = keys.get(name)
    @Suppress("unused", "FunctionName") fun put_key(name: String, key: String) = keys.put(name, key)

    @Suppress("unused") fun apps(): String = device.apps()
    @Suppress("unused") fun contacts(): String = device.contacts()
    @Suppress("unused") fun act(wish: String): Boolean = device.act(wish)
    @Suppress("unused") fun locked(): Boolean = context.getSystemService(KeyguardManager::class.java).isKeyguardLocked

    @Suppress("unused")
    fun alarm(at: Long) {
        val alarms = context.getSystemService(AlarmManager::class.java)
        val ring = PendingIntent.getBroadcast(context, 0, Intent(context, DueReceiver::class.java), PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE)
        if (at <= 0) alarms.cancel(ring)
        else if (settings.alarms) alarms.setExactAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, at, ring)
        else alarms.setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, at, ring) // may be some minutes late
    }

    @Suppress("unused")
    fun notify(text: String) = show(System.currentTimeMillis().toInt(), KronosApp.REMINDERS, "Kronos", text)

    fun show(id: Int, channel: String, title: String, text: String, opens: Intent = Intent(context, MainActivity::class.java)) {
        val open = PendingIntent.getActivity(context, id, opens, PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE)
        val notification = Notification.Builder(context, channel).setSmallIcon(R.drawable.small_icon).setContentTitle(title).setContentText(text)
            .setStyle(Notification.BigTextStyle().bigText(text)).setContentIntent(open).setAutoCancel(true)
            .setCategory(Notification.CATEGORY_REMINDER).setVisibility(Notification.VISIBILITY_PRIVATE).build()
        context.getSystemService(NotificationManager::class.java).notify(id, notification)
    }

    const val MAIN = "main"
    const val POPUP = "popup"
    const val TAG = "Kronos"
}

/** The alarm for the next reminder. */
class DueReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        val pending = goAsync()
        Engine.due()
        Engine.run { pending.finish() }
    }
}

/** After a restart, an update or a change of clock. Starting the app sets the next alarm again. */
class BootReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        if (intent.action !in ALLOWED) return
        val pending = goAsync()
        Engine.due() // also sets the alarm for the new time
        Engine.run { pending.finish() }
        val stopped = intent.action == Intent.ACTION_BOOT_COMPLETED || intent.action == Intent.ACTION_MY_PACKAGE_REPLACED
        // Android doesn't let an app turn the microphone on by itself after a restart.
        if (stopped && Engine.settings.listens) {
            Engine.show(WakeService.RESUME_ID, KronosApp.REMINDERS, "Tap to let me listen again", "Android turned the listening off when it restarted.")
        }
    }

    private companion object {
        val ALLOWED = setOf(Intent.ACTION_BOOT_COMPLETED, Intent.ACTION_MY_PACKAGE_REPLACED, Intent.ACTION_TIME_CHANGED, Intent.ACTION_TIMEZONE_CHANGED)
    }
}
