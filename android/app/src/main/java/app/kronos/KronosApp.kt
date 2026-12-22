package app.kronos

import android.app.Application
import android.app.NotificationChannel
import android.app.NotificationManager

class KronosApp : Application() {
    override fun onCreate() {
        super.onCreate()
        val manager = getSystemService(NotificationManager::class.java)
        manager.createNotificationChannel(NotificationChannel(REMINDERS, "Reminders", NotificationManager.IMPORTANCE_HIGH))
        manager.createNotificationChannel(NotificationChannel(CALLED, "When you say Hey Kronos", NotificationManager.IMPORTANCE_HIGH))
        manager.createNotificationChannel(NotificationChannel(LISTENING, "Listening in the background", NotificationManager.IMPORTANCE_LOW))
        Engine.start(this)
    }

    companion object {
        const val REMINDERS = "reminders"
        const val CALLED = "called"
        const val LISTENING = "listening"
    }
}
