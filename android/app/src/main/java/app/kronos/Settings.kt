package app.kronos

import android.Manifest
import android.app.AlarmManager
import android.app.NotificationManager
import android.content.Context
import android.content.pm.PackageManager
import android.os.Build
import android.os.PowerManager
import org.json.JSONObject

/** The user's choices on this phone, and what Android allows. */
class Settings(private val context: Context) {
    private val saved = context.getSharedPreferences("phone", Context.MODE_PRIVATE)

    fun on(name: String) = saved.getBoolean(name, true)
    fun set(name: String, on: Boolean) = saved.edit().putBoolean(name, on).apply()

    /** How the wake model spells the user's own "Hey Kronos". */
    var taught: List<String>
        get() = saved.getString("taught", "")!!.split("/").filter { it.isNotBlank() }
        set(value) = saved.edit().putString("taught", value.joinToString("/")).apply()

    val microphone get() = context.checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED
    val overlay get() = android.provider.Settings.canDrawOverlays(context)
    val alarms get() = Build.VERSION.SDK_INT < 31 || context.getSystemService(AlarmManager::class.java).canScheduleExactAlarms()
    val notifications get() = context.getSystemService(NotificationManager::class.java).areNotificationsEnabled() && alarms
    val battery get() = context.getSystemService(PowerManager::class.java).isIgnoringBatteryOptimizations(context.packageName)

    val contacts get() = context.checkSelfPermission(Manifest.permission.READ_CONTACTS) == PackageManager.PERMISSION_GRANTED

    fun state(note: String): String = JSONObject()
        .put("wake", on("wake") && microphone).put("locked", on("locked")).put("aloud", on("aloud"))
        .put("microphone", microphone).put("overlay", overlay).put("notifications", notifications).put("battery", battery).put("contacts", contacts)
        .put("secure", context.getSystemService(android.app.KeyguardManager::class.java).isDeviceSecure)
        .put("taught", taught.size).put("note", note).toString()
}
