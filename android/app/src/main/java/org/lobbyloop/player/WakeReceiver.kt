package org.lobbyloop.player

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent

/** Fires at the next scheduled "on" time. Works from screen-off, not from deep standby. */
class WakeReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent?) {
        KeepAliveService.start(context, KeepAliveService.ACTION_WAKE)
    }
}
