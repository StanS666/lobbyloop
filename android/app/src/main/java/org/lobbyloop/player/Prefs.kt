package org.lobbyloop.player

import android.content.Context

/** Device-protected storage so the URL is readable on LOCKED_BOOT_COMPLETED. */
class Prefs(context: Context) {
    private val prefs = context.createDeviceProtectedStorageContext()
        .getSharedPreferences("signage", Context.MODE_PRIVATE)

    var serverUrl: String
        get() = prefs.getString(KEY_SERVER, "") ?: ""
        set(value) = prefs.edit().putString(KEY_SERVER, value.trim().trimEnd('/')).apply()

    var screenId: String
        get() = prefs.getString(KEY_SCREEN, "main") ?: "main"
        set(value) = prefs.edit().putString(KEY_SCREEN, value.trim()).apply()

    var token: String
        get() = prefs.getString(KEY_TOKEN, "") ?: ""
        set(value) = prefs.edit().putString(KEY_TOKEN, value.trim()).apply()

    val configured: Boolean
        get() = serverUrl.startsWith("http://") || serverUrl.startsWith("https://")

    companion object {
        private const val KEY_SERVER = "server"
        private const val KEY_SCREEN = "screen"
        private const val KEY_TOKEN = "token"
    }
}
