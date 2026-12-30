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

    /** How the wake model spells the user's own "Hey Kronos" or "Hey Appolo". */
    fun taught(who: String) = saved.getString(taughtName(who), "")!!.split("/").filter { it.isNotBlank() }
    fun teach(who: String, ways: List<String>) = saved.edit().putString(taughtName(who), ways.joinToString("/")).apply()
    private fun taughtName(who: String) = if (who == Ears.APPOLO) "taught_appolo" else "taught" // the first name is from before APPOLO

    /** Whether it listens for a name in the background. One service does it for both. */
    val listens get() = (on("wake") || on("wake_appolo")) && microphone
    fun names() = "Say " + listOfNotNull("\"Hey Kronos\"".takeIf { on("wake") }, "\"Hey Appolo\"".takeIf { on("wake_appolo") }).joinToString(" or ")

    val microphone get() = context.checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED
    val overlay get() = android.provider.Settings.canDrawOverlays(context)
    val alarms get() = Build.VERSION.SDK_INT < 31 || context.getSystemService(AlarmManager::class.java).canScheduleExactAlarms()
    val notifications get() = context.getSystemService(NotificationManager::class.java).areNotificationsEnabled() && alarms
    val battery get() = context.getSystemService(PowerManager::class.java).isIgnoringBatteryOptimizations(context.packageName)

    val contacts get() = context.checkSelfPermission(Manifest.permission.READ_CONTACTS) == PackageManager.PERMISSION_GRANTED

    fun state(note: String): String = JSONObject()
        .put("wake", on("wake") && microphone).put("wakeAppolo", on("wake_appolo") && microphone).put("locked", on("locked")).put("aloud", on("aloud"))
        .put("microphone", microphone).put("overlay", overlay).put("notifications", notifications).put("battery", battery).put("contacts", contacts).put("torch", Engine.torch) // left out when null
        .put("secure", context.getSystemService(android.app.KeyguardManager::class.java).isDeviceSecure)
        .put("taught", taught(Ears.KRONOS).size).put("taughtAppolo", taught(Ears.APPOLO).size).put("note", note).toString()
}
