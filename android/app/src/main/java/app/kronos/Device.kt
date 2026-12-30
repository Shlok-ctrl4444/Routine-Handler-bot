package app.kronos

import android.app.SearchManager
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.hardware.camera2.CameraCharacteristics
import android.hardware.camera2.CameraManager
import android.media.AudioManager
import android.net.Uri
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.provider.AlarmClock
import android.provider.ContactsContract.CommonDataKinds.Phone
import android.provider.MediaStore
import android.provider.Settings as Android
import android.telephony.PhoneNumberUtils
import android.telephony.TelephonyManager
import android.util.Log
import android.view.KeyEvent
import org.json.JSONArray
import org.json.JSONObject
import java.util.Locale

/** Other apps and simple phone actions. backend/skills/device.py decides what the user meant; this only carries it out. */
class Device(private val context: Context) {
    /** Whether the light is on, whoever switched it. Null until Android has said so, and on a phone without one. */
    @Volatile var torch: Boolean? = null
        private set

    init {
        runCatching {
            val cameras = context.getSystemService(CameraManager::class.java)
            val light = withLight(cameras)
            cameras.registerTorchCallback(object : CameraManager.TorchCallback() {
                override fun onTorchModeChanged(id: String, on: Boolean) = tell(id, on)
                override fun onTorchModeUnavailable(id: String) = tell(id, false) // the camera is in use

                private fun tell(id: String, on: Boolean) {
                    if (id != light || torch == on) return
                    torch = on
                    Engine.tellPages()
                }
            }, Handler(Looper.getMainLooper()))
        }
    }

    private fun withLight(cameras: CameraManager) = cameras.cameraIdList.first { cameras.getCameraCharacteristics(it).get(CameraCharacteristics.FLASH_INFO_AVAILABLE) == true }

    /** What the home screen can open. */
    fun apps(): String {
        val list = JSONArray()
        for (found in context.packageManager.queryIntentActivities(Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_LAUNCHER), 0)) {
            val app = found.activityInfo
            list.put(JSONObject().put("name", found.loadLabel(context.packageManager).toString()).put("id", "${app.packageName}/${app.name}"))
        }
        return list.toString()
    }

    /** One entry for each number, a person's main number first. Empty when the user hasn't allowed it. */
    fun contacts(): String {
        if (!Engine.settings.contacts) return ""
        val list = JSONArray()
        val order = "${Phone.IS_SUPER_PRIMARY} DESC, ${Phone.IS_PRIMARY} DESC, ${Phone.TYPE} = ${Phone.TYPE_MOBILE} DESC"
        context.contentResolver.query(Phone.CONTENT_URI, arrayOf(Phone.DISPLAY_NAME, Phone.NUMBER), null, null, order)?.use {
            while (it.moveToNext()) {
                val name = it.getString(0) ?: continue
                list.put(JSONObject().put("name", name).put("number", it.getString(1) ?: continue))
            }
        }
        return list.toString()
    }

    /** Whether it worked. */
    fun act(json: String): Boolean = try {
        carryOut(JSONObject(json))
        true
    } catch (error: Exception) {
        Log.w(Engine.TAG, "That didn't work: ${error.javaClass.simpleName}") // the details could hold a name or a message
        false
    }

    private fun carryOut(wish: JSONObject) {
        when (wish.getString("do")) {
            "open" -> go(Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_LAUNCHER).addFlags(Intent.FLAG_ACTIVITY_RESET_TASK_IF_NEEDED)
                .setComponent(wish.getString("id").split("/").let { ComponentName(it[0], it[1]) }))
            "view" -> go(Intent(Intent.ACTION_VIEW, Uri.parse(wish.getString("uri"))))
            "settings" -> go(Intent(settingsPage(wish.getString("page"))))
            "alarm" -> go(Intent(AlarmClock.ACTION_SET_ALARM).putExtra(AlarmClock.EXTRA_HOUR, wish.getInt("hour")).putExtra(AlarmClock.EXTRA_MINUTES, wish.getInt("minute"))
                .putExtra(AlarmClock.EXTRA_SKIP_UI, true).apply {
                    // Here Monday is 0. In Android's Calendar, Sunday is 1.
                    val days = wish.getString("days").map { (it.digitToInt() + 1) % 7 + 1 }
                    if (days.isNotEmpty()) putExtra(AlarmClock.EXTRA_DAYS, ArrayList(days))
                    named(wish)
                })
            "timer" -> go(Intent(AlarmClock.ACTION_SET_TIMER).putExtra(AlarmClock.EXTRA_LENGTH, wish.getInt("seconds")).putExtra(AlarmClock.EXTRA_SKIP_UI, true).apply { named(wish) })
            "alarms" -> go(Intent(if (wish.getBoolean("timer")) AlarmClock.ACTION_SHOW_TIMERS else AlarmClock.ACTION_SHOW_ALARMS))
            "camera" -> go(Intent(if (wish.getBoolean("video")) MediaStore.INTENT_ACTION_VIDEO_CAMERA else MediaStore.INTENT_ACTION_STILL_IMAGE_CAMERA)
                .apply { if (wish.getBoolean("selfie")) putExtra("android.intent.extras.CAMERA_FACING", 1).putExtra("android.intent.extra.USE_FRONT_CAMERA", true) })
            "dial" -> go(Intent(Intent.ACTION_DIAL, Uri.fromParts("tel", wish.getString("number"), null)))
            "sms" -> go(Intent(Intent.ACTION_SENDTO, Uri.fromParts("smsto", wish.getString("number"), null)).putExtra("sms_body", wish.getString("text")))
            "whatsapp" -> whatsapp(wish.getString("number"), wish.getString("text"))
            "play" -> play(wish.getString("what"))
            "torch" -> torch(wish.getBoolean("on"))
            "volume" -> volume(wish)
            "media" -> afterTalking { press(KEYS.getValue(wish.getString("key"))) }
            else -> throw IllegalArgumentException()
        }
    }

    private fun go(intent: Intent) = context.startActivity(intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))

    private fun Intent.named(wish: JSONObject) { wish.getString("label").ifEmpty { null }?.let { putExtra(AlarmClock.EXTRA_MESSAGE, it) } }

    private fun settingsPage(page: String) = when (page) {
        "wifi" -> if (Build.VERSION.SDK_INT >= 29) Android.Panel.ACTION_WIFI else Android.ACTION_WIFI_SETTINGS
        "data" -> if (Build.VERSION.SDK_INT >= 29) Android.Panel.ACTION_INTERNET_CONNECTIVITY else Android.ACTION_WIRELESS_SETTINGS
        "bluetooth" -> Android.ACTION_BLUETOOTH_SETTINGS
        "hotspot" -> Android.ACTION_WIRELESS_SETTINGS
        "location" -> Android.ACTION_LOCATION_SOURCE_SETTINGS
        "airplane" -> Android.ACTION_AIRPLANE_MODE_SETTINGS
        "display" -> Android.ACTION_DISPLAY_SETTINGS
        "battery" -> Android.ACTION_BATTERY_SAVER_SETTINGS
        "sound" -> Android.ACTION_SOUND_SETTINGS
        "nfc" -> Android.ACTION_NFC_SETTINGS
        else -> Android.ACTION_SETTINGS
    }

    private fun whatsapp(number: String, text: String) {
        val phone = context.getSystemService(TelephonyManager::class.java)
        val country = phone.simCountryIso.orEmpty().ifEmpty { phone.networkCountryIso.orEmpty() }.ifEmpty { Locale.getDefault().country }.uppercase(Locale.ROOT)
        val whole = PhoneNumberUtils.formatNumberToE164(number, country) ?: number // WhatsApp needs the country's code
        val chat = Uri.parse("https://wa.me/${whole.filter { it.isDigit() }}").buildUpon().apply { if (text.isNotEmpty()) appendQueryParameter("text", text) }.build()
        if (runCatching { go(Intent(Intent.ACTION_VIEW, chat).setPackage("com.whatsapp")) }.isFailure) go(Intent(Intent.ACTION_VIEW, chat).setPackage("com.whatsapp.w4b"))
    }

    private fun play(what: String) {
        val search = Intent(MediaStore.INTENT_ACTION_MEDIA_PLAY_FROM_SEARCH).putExtra(MediaStore.EXTRA_MEDIA_FOCUS, "vnd.android.cursor.item/*").putExtra(SearchManager.QUERY, what)
        if (runCatching { go(search) }.isFailure) {
            go(Intent(Intent.ACTION_VIEW, Uri.parse("https://www.youtube.com/results").buildUpon().appendQueryParameter("search_query", what).build()))
        }
    }

    private fun torch(on: Boolean) {
        val cameras = context.getSystemService(CameraManager::class.java)
        cameras.setTorchMode(withLight(cameras), on)
    }

    private fun volume(wish: JSONObject) {
        val audio = context.getSystemService(AudioManager::class.java)
        if (wish.has("to")) {
            val most = audio.getStreamMaxVolume(AudioManager.STREAM_MUSIC)
            audio.setStreamVolume(AudioManager.STREAM_MUSIC, (most * wish.getInt("to") + 50) / 100, AudioManager.FLAG_SHOW_UI)
        } else repeat(2) {
            audio.adjustStreamVolume(AudioManager.STREAM_MUSIC, if (wish.getInt("by") > 0) AudioManager.ADJUST_RAISE else AudioManager.ADJUST_LOWER, AudioManager.FLAG_SHOW_UI)
        }
    }

    private fun press(key: Int) {
        val audio = context.getSystemService(AudioManager::class.java)
        for (action in intArrayOf(KeyEvent.ACTION_DOWN, KeyEvent.ACTION_UP)) audio.dispatchMediaKeyEvent(KeyEvent(action, key))
    }

    /** Music would stop again for his voice and for the pop-up's listening, so both end first. */
    private fun afterTalking(task: () -> Unit) {
        val screen = Handler(Looper.getMainLooper())
        screen.postDelayed({
            PopupActivity.close()
            screen.postDelayed({ runCatching(task) }, 400)
        }, 1800)
    }

    private companion object {
        val KEYS = mapOf("play" to KeyEvent.KEYCODE_MEDIA_PLAY, "pause" to KeyEvent.KEYCODE_MEDIA_PAUSE, "next" to KeyEvent.KEYCODE_MEDIA_NEXT, "previous" to KeyEvent.KEYCODE_MEDIA_PREVIOUS)
    }
}
