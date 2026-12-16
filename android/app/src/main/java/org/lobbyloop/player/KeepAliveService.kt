package org.lobbyloop.player

import android.app.AlarmManager
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.os.Build
import android.os.IBinder
import android.os.SystemClock
import androidx.core.app.NotificationCompat
import androidx.core.app.ServiceCompat

class KeepAliveService : Service() {
    override fun onBind(intent: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        startInForeground()
        val action = intent?.action ?: ACTION_WATCH
        bringUp(action)
        scheduleWatchdog()
        scheduleMorning()
        return START_STICKY
    }

    private fun startInForeground() {
        val manager = getSystemService(NotificationManager::class.java)
        if (Build.VERSION.SDK_INT >= 26) {
            val channel = NotificationChannel(
                CHANNEL,
                getString(R.string.notif_channel),
                NotificationManager.IMPORTANCE_LOW,
            )
            manager?.createNotificationChannel(channel)
        }
        val launch = PendingIntent.getActivity(
            this,
            1,
            Intent(this, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK),
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT,
        )
        val notification = NotificationCompat.Builder(this, CHANNEL)
            .setSmallIcon(R.drawable.ic_notify)
            .setContentTitle(getString(R.string.notif_title))
            .setContentText(getString(R.string.notif_text))
            .setContentIntent(launch)
            .setFullScreenIntent(launch, true)
            .setOngoing(true)
            .setPriority(NotificationCompat.PRIORITY_LOW)
            .build()
        try {
            if (Build.VERSION.SDK_INT >= 34) {
                ServiceCompat.startForeground(
                    this,
                    NOTIFICATION_ID,
                    notification,
                    ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE,
                )
            } else {
                startForeground(NOTIFICATION_ID, notification)
            }
        } catch (_: Exception) {
            // HyperOS may reject the foreground service. Playback still works while the activity is open.
        }
    }

    private fun bringUp(action: String) {
        val play = shouldPlay()
        if (action == ACTION_WATCH && (MainActivity.resumed || !play)) return
        try {
            startActivity(
                Intent(this, MainActivity::class.java)
                    .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_SINGLE_TOP),
            )
        } catch (_: Exception) {
            // Background activity starts are blocked on many builds. The full-screen intent is the other try.
        }
    }

    private fun shouldPlay(): Boolean {
        val json = CacheStore(this).loadPlaylistJson() ?: return true
        val payload = runCatching { parseSync(json) }.getOrNull() ?: return true
        return PlaylistPolicy.offlineMode(payload) == "play"
    }

    private fun scheduleWatchdog() {
        val alarm = getSystemService(AlarmManager::class.java) ?: return
        val pending = PendingIntent.getService(
            this,
            2,
            Intent(this, KeepAliveService::class.java).setAction(ACTION_WATCH),
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT,
        )
        alarm.setAndAllowWhileIdle(
            AlarmManager.ELAPSED_REALTIME_WAKEUP,
            SystemClock.elapsedRealtime() + WATCHDOG_MS,
            pending,
        )
    }

    private fun scheduleMorning() {
        val json = CacheStore(this).loadPlaylistJson() ?: return
        val payload = runCatching { parseSync(json) }.getOrNull() ?: return
        val whenMillis = PlaylistPolicy.nextOnEpochMillis(
            payload.power.schedule,
            System.currentTimeMillis(),
            payload.timezone,
        ) ?: return
        val alarm = getSystemService(AlarmManager::class.java) ?: return
        val pending = PendingIntent.getBroadcast(
            this,
            3,
            Intent(this, WakeReceiver::class.java),
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT,
        )
        try {
            if (Build.VERSION.SDK_INT >= 31 && !alarm.canScheduleExactAlarms()) {
                alarm.setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, whenMillis, pending)
            } else {
                alarm.setExactAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, whenMillis, pending)
            }
        } catch (_: SecurityException) {
            alarm.setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, whenMillis, pending)
        }
    }

    companion object {
        const val ACTION_BOOT = "org.lobbyloop.player.BOOT"
        const val ACTION_WAKE = "org.lobbyloop.player.WAKE"
        const val ACTION_WATCH = "org.lobbyloop.player.WATCH"
        private const val CHANNEL = "signage"
        private const val NOTIFICATION_ID = 7
        private const val WATCHDOG_MS = 5 * 60_000L

        fun start(context: Context, action: String) {
            val intent = Intent(context, KeepAliveService::class.java).setAction(action)
            try {
                if (Build.VERSION.SDK_INT >= 26) context.startForegroundService(intent)
                else context.startService(intent)
            } catch (_: Exception) {
                try {
                    context.startService(intent)
                } catch (_: Exception) {
                    // The activity-as-launcher path does not need the service.
                }
            }
        }
    }
}
