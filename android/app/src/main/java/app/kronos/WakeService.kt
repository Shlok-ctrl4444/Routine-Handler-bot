package app.kronos

import android.app.KeyguardManager
import android.app.Notification
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.os.Build
import android.util.Log

/** Keeps the app alive to listen for "Hey Kronos" and "Hey Appolo". Android shows a notification while it runs. */
class WakeService : Service() {
    override fun onBind(intent: Intent?) = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        if (intent?.action == STOP) {
            Engine.settings.set("wake", false)
            Engine.settings.set("wake_appolo", false)
            Engine.tellPages()
            stopSelf()
            return START_NOT_STICKY
        }
        try {
            if (Build.VERSION.SDK_INT >= 30) startForeground(ID, notification(), ServiceInfo.FOREGROUND_SERVICE_TYPE_MICROPHONE) else startForeground(ID, notification())
        } catch (error: Exception) { // Android restarted it, and then the microphone needs a tap
            Log.w(Engine.TAG, "Can't listen from the background", error)
            Engine.show(RESUME_ID, KronosApp.REMINDERS, "Tap to let me listen again", "Android stopped the listening in the background.")
            stopSelf()
            return START_NOT_STICKY
        }
        Engine.ears.startWaiting(::called)
        return START_STICKY
    }

    override fun onDestroy() {
        Engine.ears.stopWaiting()
        super.onDestroy()
    }

    /** Someone said a name. Brings up that companion, unless the app is already open. */
    private fun called(who: String): Boolean {
        if (!Engine.settings.on(if (who == Ears.APPOLO) "wake_appolo" else "wake")) return false
        if (MainActivity.visible) return true
        val locked = getSystemService(KeyguardManager::class.java).isKeyguardLocked
        if (locked && !Engine.settings.on("locked")) return false
        val popup = Intent(this, PopupActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_NO_ANIMATION).putExtra("who", who)
        if (!Engine.settings.overlay) { // Android wouldn't let it come up by itself
            Engine.show(RESUME_ID, KronosApp.CALLED, "Yes?", "Tap to talk. Allow \"Display over other apps\" and I'll come up by myself.", popup.putExtra("listen", true))
            return false
        }
        startActivity(popup)
        return true
    }

    private fun notification(): Notification {
        val open = PendingIntent.getActivity(this, 1, Intent(this, MainActivity::class.java), PendingIntent.FLAG_IMMUTABLE)
        val stop = PendingIntent.getService(this, 2, Intent(this, WakeService::class.java).setAction(STOP), PendingIntent.FLAG_IMMUTABLE)
        return Notification.Builder(this, KronosApp.LISTENING).setSmallIcon(R.drawable.small_icon).setContentTitle(Engine.settings.names())
            .setContentText("Listening on this phone only.").setContentIntent(open).setOngoing(true)
            .addAction(Notification.Action.Builder(null, "Stop listening", stop).build()).build()
    }

    companion object {
        private const val ID = 1
        const val RESUME_ID = 2
        private const val STOP = "stop"

        /** Starts or stops it to match the user's choice. Only works while the app is on screen. */
        fun match(context: Context) {
            val service = Intent(context, WakeService::class.java)
            if (Engine.settings.listens) context.startForegroundService(service) else context.stopService(service)
        }
    }
}
