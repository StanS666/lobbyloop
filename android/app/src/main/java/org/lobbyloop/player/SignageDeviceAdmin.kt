package org.lobbyloop.player

import android.app.Activity
import android.app.admin.DeviceAdminReceiver
import android.app.admin.DevicePolicyManager
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.content.res.Configuration
import android.os.Build
import android.os.PowerManager

class SignageDeviceAdmin : DeviceAdminReceiver()

object DeviceControls {
    fun component(context: Context) = ComponentName(context, SignageDeviceAdmin::class.java)

    fun isAdmin(context: Context): Boolean {
        val manager = context.getSystemService(DevicePolicyManager::class.java) ?: return false
        return manager.isAdminActive(component(context))
    }

    /**
     * HyperOS television builds resolve the device-admin intent but never show a working
     * toggle. Hide the button there. Phones and TVs that actually resolve the settings
     * activity still get it. An already-active admin stays visible.
     */
    fun canRequestAdmin(context: Context): Boolean {
        if (isAdmin(context)) return true
        val intent = Intent(DevicePolicyManager.ACTION_ADD_DEVICE_ADMIN).apply {
            putExtra(DevicePolicyManager.EXTRA_DEVICE_ADMIN, component(context))
        }
        val resolved = context.packageManager.queryIntentActivities(intent, PackageManager.MATCH_DEFAULT_ONLY)
        if (resolved.isEmpty()) return false
        if (isXiaomiTelevision(context)) return false
        return true
    }

    private fun isXiaomiTelevision(context: Context): Boolean {
        val uiMode = context.resources.configuration.uiMode and Configuration.UI_MODE_TYPE_MASK
        val television = uiMode == Configuration.UI_MODE_TYPE_TELEVISION ||
            context.packageManager.hasSystemFeature(PackageManager.FEATURE_LEANBACK)
        if (!television) return false
        val brand = listOf(Build.MANUFACTURER, Build.BRAND, Build.DEVICE).joinToString(" ").lowercase()
        return "xiaomi" in brand || "redmi" in brand || "mitv" in brand
    }

    fun requestAdmin(activity: Activity) {
        val intent = Intent(DevicePolicyManager.ACTION_ADD_DEVICE_ADMIN).apply {
            putExtra(DevicePolicyManager.EXTRA_DEVICE_ADMIN, component(activity))
            putExtra(DevicePolicyManager.EXTRA_ADD_EXPLANATION, activity.getString(R.string.admin_reason))
        }
        activity.startActivity(intent)
    }

    /** Turns the panel off only after the owner accepts device admin. Deep standby still needs ADB or WoL. */
    fun lockNow(context: Context): Boolean {
        if (!isAdmin(context)) return false
        return try {
            context.getSystemService(DevicePolicyManager::class.java)?.lockNow()
            true
        } catch (_: Exception) {
            false
        }
    }

    @Suppress("DEPRECATION")
    fun pokeScreen(context: Context) {
        try {
            val power = context.getSystemService(PowerManager::class.java) ?: return
            val lock = power.newWakeLock(
                PowerManager.SCREEN_BRIGHT_WAKE_LOCK or PowerManager.ACQUIRE_CAUSES_WAKEUP,
                "signage:wake",
            )
            lock.acquire(3_000)
        } catch (_: Exception) {
            // Best effort. A sleeping SoC will not run this code at all.
        }
    }
}
