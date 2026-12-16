package org.lobbyloop.player

import android.os.Bundle
import android.widget.Button
import android.widget.EditText
import android.widget.TextView
import androidx.appcompat.app.AppCompatActivity
import androidx.lifecycle.lifecycleScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

class SettingsActivity : AppCompatActivity() {
    private lateinit var prefs: Prefs

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_settings)
        prefs = Prefs(this)
        val server = findViewById<EditText>(R.id.server)
        val screen = findViewById<EditText>(R.id.screen)
        val token = findViewById<EditText>(R.id.token)
        val status = findViewById<TextView>(R.id.status)
        server.setText(prefs.serverUrl)
        screen.setText(prefs.screenId.ifBlank { "main" })
        token.setText(prefs.token)
        findViewById<TextView>(R.id.version).text = getString(R.string.version_line, BuildConfig.VERSION_NAME)
        refreshAdmin()
        if (server.text.isNullOrBlank()) server.requestFocus() else findViewById<Button>(R.id.save).requestFocus()

        findViewById<Button>(R.id.test).setOnClickListener {
            val url = server.text.toString().trim().trimEnd('/')
            val screenId = screen.text.toString().trim().lowercase()
            if (!valid(url, screenId, status)) return@setOnClickListener
            status.setText(R.string.testing)
            lifecycleScope.launch {
                val message = withContext(Dispatchers.IO) {
                    try {
                        val body = ApiClient(url, token.text.toString().trim()).syncBody(screenId)
                        val count = parseSync(body).items.size
                        getString(R.string.connected, count)
                    } catch (error: Exception) {
                        friendlyConnection(error)
                    }
                }
                status.text = message
            }
        }
        findViewById<Button>(R.id.save).setOnClickListener {
            val url = server.text.toString().trim().trimEnd('/')
            val screenId = screen.text.toString().trim().lowercase()
            if (!valid(url, screenId, status)) return@setOnClickListener
            prefs.serverUrl = url
            prefs.screenId = screenId
            prefs.token = token.text.toString().trim()
            setResult(RESULT_OK)
            finish()
        }
        findViewById<Button>(R.id.admin).setOnClickListener {
            DeviceControls.requestAdmin(this)
        }
        findViewById<Button>(R.id.clear_cache).setOnClickListener {
            CacheStore(this).clear()
            status.setText(R.string.cache_cleared)
        }
    }

    override fun onResume() {
        super.onResume()
        refreshAdmin()
    }

    private fun refreshAdmin() {
        val button = findViewById<Button>(R.id.admin)
        val view = findViewById<TextView>(R.id.admin_state)
        when {
            DeviceControls.isAdmin(this) -> {
                button.visibility = android.view.View.VISIBLE
                button.isEnabled = false
                view.setText(R.string.admin_on)
            }
            DeviceControls.canRequestAdmin(this) -> {
                button.visibility = android.view.View.VISIBLE
                button.isEnabled = true
                view.setText(R.string.admin_off)
            }
            else -> {
                button.visibility = android.view.View.GONE
                button.isEnabled = false
                view.setText(R.string.admin_unsupported)
                findViewById<Button>(R.id.save).nextFocusDownId = R.id.clear_cache
                findViewById<Button>(R.id.clear_cache).nextFocusUpId = R.id.save
            }
        }
    }

    private fun valid(url: String, screenId: String, status: TextView): Boolean {
        if (!url.startsWith("http://") && !url.startsWith("https://")) {
            status.setText(R.string.bad_url)
            return false
        }
        if (!screenId.matches(Regex("^[a-z][a-z0-9-]{0,31}$"))) {
            status.setText(R.string.bad_screen)
            return false
        }
        return true
    }
}
