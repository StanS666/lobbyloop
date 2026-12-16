package org.lobbyloop.player

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent

/** HyperOS often drops this broadcast for sideloaded apps. The HOME intent is the fallback. */
class BootReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent?) {
        when (intent?.action) {
            Intent.ACTION_BOOT_COMPLETED,
            Intent.ACTION_LOCKED_BOOT_COMPLETED,
            Intent.ACTION_MY_PACKAGE_REPLACED ->
                KeepAliveService.start(context, KeepAliveService.ACTION_BOOT)
        }
    }
}
