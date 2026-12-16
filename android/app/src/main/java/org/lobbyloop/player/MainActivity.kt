package org.lobbyloop.player

import android.Manifest
import android.app.ActivityManager
import android.content.Intent
import android.graphics.Bitmap
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.view.KeyEvent
import android.view.View
import android.view.WindowManager
import androidx.media3.common.C
import android.widget.Button
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.TextView
import androidx.activity.result.contract.ActivityResultContracts
import androidx.appcompat.app.AppCompatActivity
import androidx.core.view.WindowCompat
import androidx.core.view.WindowInsetsCompat
import androidx.core.view.WindowInsetsControllerCompat
import androidx.lifecycle.lifecycleScope
import androidx.media3.common.MediaItem as ExoItem
import androidx.media3.common.PlaybackException
import androidx.media3.common.Player
import androidx.media3.exoplayer.DefaultLoadControl
import androidx.media3.exoplayer.ExoPlayer
import androidx.media3.ui.PlayerView
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.ensureActive
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import org.json.JSONArray
import org.json.JSONObject

/**
 * Full-screen slideshow. One bitmap or one hardware decoder at a time.
 * 4K photos are subsampled; 4K video stays on the MediaCodec surface and is not copied into the heap.
 */
class MainActivity : AppCompatActivity() {
    private lateinit var prefs: Prefs
    private lateinit var cache: CacheStore
    private lateinit var still: ImageView
    private lateinit var playerView: PlayerView
    private lateinit var idle: LinearLayout
    private lateinit var idleMessage: TextView
    private lateinit var settingsButton: Button
    private lateinit var statusView: TextView
    private lateinit var blackout: View

    private val ui = Handler(Looper.getMainLooper())

    // Own queue: advance(), onPause() and enterBlackout() clear `ui` wholesale,
    // which must not take the status banner's auto-hide with it.
    private val statusUi = Handler(Looper.getMainLooper())
    private val statusTimeout = Runnable { statusView.visibility = View.GONE }
    private var player: ExoPlayer? = null
    private var bitmap: Bitmap? = null
    private var playlist: SyncPayload? = null
    private var playingItem: Slide? = null
    private var syncJob: Job? = null
    private var index = 0
    private var generation = 0
    private var activeToken = 0
    private var acceptEnded = false
    private var powerMode = "play"
    private var foreground = false
    private var needResume = false
    private var offlineAnnounced = false
    private var skewAnnounced = false
    private var upCount = 0
    private var lastUp = 0L
    private val settings = registerForActivityResult(ActivityResultContracts.StartActivityForResult()) {
        if (it.resultCode == RESULT_OK) {
            if (playlist == null) showIdle(getString(R.string.syncing), showButton = false)
            startSync()
        }
    }

    private val playerListener = object : Player.Listener {
        override fun onPlaybackStateChanged(playbackState: Int) {
            if (playbackState == Player.STATE_ENDED && acceptEnded) {
                val token = activeToken
                acceptEnded = false
                finishItem(token)
            }
        }

        override fun onPlayerError(error: PlaybackException) {
            showStatus(getString(R.string.skip_bad))
            val token = activeToken
            acceptEnded = false
            ui.postDelayed({ finishItem(token) }, 800)
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        fillPhysicalPanel()
        setContentView(R.layout.activity_main)
        prefs = Prefs(this)
        cache = CacheStore(this)
        still = findViewById(R.id.still)
        playerView = findViewById(R.id.player)
        idle = findViewById(R.id.idle)
        idleMessage = findViewById(R.id.idle_message)
        settingsButton = findViewById(R.id.open_settings)
        statusView = findViewById(R.id.status)
        blackout = findViewById(R.id.blackout)
        settingsButton.setOnClickListener { openSettings() }
        if (Build.VERSION.SDK_INT >= 33) {
            if (checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != android.content.pm.PackageManager.PERMISSION_GRANTED) {
                requestPermissions(arrayOf(Manifest.permission.POST_NOTIFICATIONS), 1)
            }
        }
        KeepAliveService.start(this, KeepAliveService.ACTION_WATCH)
        if (!prefs.configured) showNeedsSetup()
        handleSignageIntent(intent)
        startSync()
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        setIntent(intent)
        handleSignageIntent(intent)
    }

    /** NAS calls this before cmd power sleep so FLAG_KEEP_SCREEN_ON cannot cancel it. */
    private fun handleSignageIntent(intent: Intent?) {
        if (intent == null) return
        if (intent.getBooleanExtra(EXTRA_BLACKOUT, false)) {
            intent.removeExtra(EXTRA_BLACKOUT)
            powerMode = "blackout"
            enterBlackout()
        } else if (intent.getBooleanExtra(EXTRA_WAKE, false)) {
            intent.removeExtra(EXTRA_WAKE)
            powerMode = "play"
            blackout.visibility = View.GONE
            holdScreen(true)
            DeviceControls.pokeScreen(this)
            if (foreground && playlist != null) advance()
        }
    }

    /** Cover the physical panel, including the overscan margin the TV otherwise leaves black. */
    private fun fillPhysicalPanel() {
        WindowCompat.setDecorFitsSystemWindows(window, false)
        window.addFlags(
            WindowManager.LayoutParams.FLAG_FULLSCREEN or
                WindowManager.LayoutParams.FLAG_LAYOUT_IN_SCREEN or
                WindowManager.LayoutParams.FLAG_LAYOUT_NO_LIMITS,
        )
        if (Build.VERSION.SDK_INT >= 28) {
            val params = window.attributes
            params.layoutInDisplayCutoutMode = WindowManager.LayoutParams.LAYOUT_IN_DISPLAY_CUTOUT_MODE_SHORT_EDGES
            window.attributes = params
        }
    }

    private fun holdScreen(on: Boolean) {
        if (on && powerMode != "blackout") {
            window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        } else {
            window.clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
            if (::still.isInitialized) still.keepScreenOn = false
            if (::playerView.isInitialized) playerView.keepScreenOn = false
        }
    }

    override fun onResume() {
        super.onResume()
        foreground = true
        resumed = true
        hideSystemUi()
        if (needResume) {
            needResume = false
            if (powerMode != "blackout" && playlist != null) advance()
        }
    }

    override fun onPause() {
        foreground = false
        resumed = false
        needResume = true
        acceptEnded = false
        player?.pause()
        ui.removeCallbacksAndMessages(null)
        super.onPause()
    }

    override fun onDestroy() {
        syncJob?.cancel()
        ui.removeCallbacksAndMessages(null)
        statusUi.removeCallbacksAndMessages(null)
        acceptEnded = false
        player?.removeListener(playerListener)
        player?.release()
        player = null
        releaseStill()
        super.onDestroy()
    }

    override fun onWindowFocusChanged(hasFocus: Boolean) {
        super.onWindowFocusChanged(hasFocus)
        if (hasFocus) hideSystemUi()
    }

    override fun onKeyDown(keyCode: Int, event: KeyEvent): Boolean {
        if (keyCode == KeyEvent.KEYCODE_MENU || keyCode == KeyEvent.KEYCODE_SETTINGS) {
            openSettings()
            return true
        }
        if (keyCode == KeyEvent.KEYCODE_DPAD_UP) {
            val now = android.os.SystemClock.uptimeMillis()
            if (now - lastUp > 2_000) upCount = 0
            upCount += 1
            lastUp = now
            if (upCount >= 5) {
                upCount = 0
                openSettings()
                return true
            }
        }
        if (keyCode == KeyEvent.KEYCODE_DPAD_CENTER && settingsButton.visibility != View.VISIBLE) {
            event.startTracking()
            return true
        }
        return super.onKeyDown(keyCode, event)
    }

    override fun onKeyLongPress(keyCode: Int, event: KeyEvent): Boolean {
        if (keyCode == KeyEvent.KEYCODE_DPAD_CENTER) {
            openSettings()
            return true
        }
        return super.onKeyLongPress(keyCode, event)
    }

    private fun openSettings() {
        settings.launch(Intent(this, SettingsActivity::class.java))
    }

    private fun startSync() {
        syncJob?.cancel()
        syncJob = lifecycleScope.launch(Dispatchers.IO) {
            cache.loadPlaylistJson()?.let { raw ->
                runCatching { parseSync(raw) }.getOrNull()?.let { cached ->
                    withContext(Dispatchers.Main) { onPlaylist(cached, fromCache = true) }
                }
            }
            while (isActive) {
                val wait = if (!prefs.configured) {
                    withContext(Dispatchers.Main) { showNeedsSetup() }
                    15
                } else {
                    try {
                        val api = ApiClient(prefs.serverUrl, prefs.token)
                        val body = api.syncBody(prefs.screenId)
                        ensureActive()
                        val parsed = parseSync(body)
                        cache.savePlaylist(body)
                        withContext(Dispatchers.Main) { onPlaylist(parsed, fromCache = false) }
                        runCatching { sendHeartbeat(api, parsed) }
                        runCatching { api.downloadMissingSafe(parsed) }
                        parsed.pollIntervalSec
                    } catch (_: Exception) {
                        withContext(Dispatchers.Main) { onSyncFailed() }
                        30
                    }
                }
                delay(wait.coerceIn(15, 300) * 1000L)
            }
        }
    }

    private fun ApiClient.downloadMissingSafe(parsed: SyncPayload) {
        cache.downloadMissing(this, parsed.items) { mediaId ->
            lifecycleScope.launch(Dispatchers.Main) {
                if (powerMode == "play" && idle.visibility == View.VISIBLE && playlist?.items?.any { it.mediaId == mediaId } == true) {
                    advance()
                }
            }
        }
    }

    private fun sendHeartbeat(api: ApiClient, payload: SyncPayload) {
        val mode = when {
            powerMode == "blackout" -> "blackout"
            playingItem != null -> "playing"
            else -> "idle"
        }
        val body = JSONObject()
            .put("screen_id", prefs.screenId)
            .put("app_version", BuildConfig.VERSION_NAME)
            .put("ip", localIpv4())
            .put("mode", mode)
            .put("current_item_id", playingItem?.itemId ?: "")
            .put("current_media_name", playingItem?.name ?: "")
            .put("cache_count", cache.cacheCount())
            .put("cache_bytes", cache.cacheBytes())
            .put("free_bytes", freeBytes(filesDir))
            .put("device_admin", DeviceControls.isAdmin(this))
            .put("revision", payload.revision)
            .put("message", "")
        runCatching { api.heartbeat(body) }
    }

    private fun onPlaylist(payload: SyncPayload, fromCache: Boolean) {
        val changed = playlist == null || payload.revision != playlist?.revision
        val wasBlackout = powerMode == "blackout"
        playlist = payload
        val mode = if (fromCache) PlaylistPolicy.offlineMode(payload) else payload.power.mode
        applyPower(mode)
        if (!fromCache) {
            offlineAnnounced = false
            if (statusView.text.toString() == getString(R.string.offline)) hideStatus()
            val skew = PlaylistPolicy.clockSkewMinutes(payload.serverTime, System.currentTimeMillis())
            if (!skewAnnounced && skew != null && skew > 3) {
                skewAnnounced = true
                showStatus(getString(R.string.clock_skew))
            }
            handleCommands(payload)
            KeepAliveService.start(this, KeepAliveService.ACTION_WATCH)
        }
        val showing = still.drawable != null || playerView.visibility == View.VISIBLE
        if (foreground && powerMode == "play" && (changed || wasBlackout || !showing)) {
            if (changed || wasBlackout) index = 0
            advance()
        }
    }

    private fun onSyncFailed() {
        val cached = playlist
        if (cached == null) {
            showIdle(getString(R.string.sync_error), showButton = true)
            return
        }
        applyPower(PlaylistPolicy.offlineMode(cached))
        if (!offlineAnnounced && powerMode == "play") {
            offlineAnnounced = true
            showStatus(getString(R.string.offline))
        }
    }

    private fun handleCommands(payload: SyncPayload) {
        if (payload.commands.isEmpty()) return
        val results = JSONArray()
        for (command in payload.commands) {
            val admin = DeviceControls.isAdmin(this)
            var locked = false
            when (command.type) {
                "local_sleep", "blackout" -> {
                    if (powerMode != "blackout") {
                        powerMode = "blackout"
                        enterBlackout()
                    }
                    if (command.type == "local_sleep") locked = DeviceControls.lockNow(this)
                }
                "local_wake", "play" -> DeviceControls.pokeScreen(this)
            }
            results.put(
                JSONObject()
                    .put("type", command.type)
                    .put("ok", true)
                    .put("device_admin", admin)
                    .put("detail", if (locked) "已尝试本机息屏" else "已执行"),
            )
        }
        val ids = payload.commands.map { it.id }
        val screenId = prefs.screenId
        val token = prefs.token
        val base = prefs.serverUrl
        lifecycleScope.launch(Dispatchers.IO) {
            runCatching { ApiClient(base, token).ack(screenId, ids, results) }
        }
    }

    private fun applyPower(mode: String) {
        powerMode = mode
        if (mode == "blackout") {
            if (blackout.visibility != View.VISIBLE) enterBlackout()
        } else {
            blackout.visibility = View.GONE
            holdScreen(true)
        }
    }

    private fun enterBlackout() {
        generation += 1
        ui.removeCallbacksAndMessages(null)
        acceptEnded = false
        player?.pause()
        player?.stop()
        player?.clearMediaItems()
        releaseStill()
        playerView.visibility = View.GONE
        idle.visibility = View.GONE
        hideStatus()
        blackout.visibility = View.VISIBLE
        holdScreen(false)
        playingItem = null
    }

    private fun advance() {
        if (powerMode == "blackout" || !foreground) return
        generation += 1
        val token = generation
        activeToken = token
        ui.removeCallbacksAndMessages(null)
        acceptEnded = false
        val payload = playlist
        if (payload == null) {
            showNeedsSetup()
            return
        }
        val clock = PlaylistPolicy.wallClock(System.currentTimeMillis(), payload.timezone)
        val visible = PlaylistPolicy.visibleItems(payload.items, clock.date, clock.time, clock.weekday)
        if (visible.isEmpty()) {
            playingItem = null
            showIdle(getString(R.string.idle_empty), showButton = !prefs.configured)
            ui.postDelayed({ finishItem(token) }, 60_000)
            return
        }
        if (index >= visible.size) index = 0
        val item = visible[index]
        index += 1
        playingItem = item
        val file = cache.fileFor(item.mediaId, item.sha256)
        if (file == null) {
            ui.postDelayed({ finishItem(token) }, 600)
            return
        }
        val dwell = PlaylistPolicy.playDurationSec(item, payload.defaultImageDuration)
        if (item.kind == "image") {
            showImage(file, token, (dwell ?: payload.defaultImageDuration) * 1000L)
        } else {
            val limit = when {
                dwell != null -> dwell * 1000L
                item.durationMs != null -> item.durationMs + 2_000L
                else -> 60_000L
            }
            showVideo(file, token, limit)
        }
    }

    private fun finishItem(token: Int) {
        if (token != generation) return
        advance()
    }

    private fun showImage(file: java.io.File, token: Int, dwellMs: Long) {
        val (reqW, reqH) = targetSize()
        lifecycleScope.launch {
            val decoded = withContext(Dispatchers.IO) { decodeSampled(file, reqW, reqH) }
            if (token != generation) {
                decoded?.recycle()
                return@launch
            }
            if (decoded == null) {
                showStatus(getString(R.string.skip_bad))
                finishItem(token)
                return@launch
            }
            acceptEnded = false
            player?.pause()
            player?.stop()
            player?.clearMediaItems()
            playerView.visibility = View.GONE
            idle.visibility = View.GONE
            blackout.visibility = View.GONE
            releaseStill()
            bitmap = decoded
            still.setImageBitmap(decoded)
            still.visibility = View.VISIBLE
            holdScreen(true)
            ui.postDelayed({ finishItem(token) }, dwellMs.coerceIn(1_000L, 3_600_000L))
        }
    }

    private fun showVideo(file: java.io.File, token: Int, limitMs: Long) {
        releaseStill()
        still.visibility = View.GONE
        idle.visibility = View.GONE
        blackout.visibility = View.GONE
        val exo = ensurePlayer()
        exo.videoScalingMode = C.VIDEO_SCALING_MODE_SCALE_TO_FIT_WITH_CROPPING
        acceptEnded = false
        exo.stop()
        exo.clearMediaItems()
        exo.setMediaItem(ExoItem.fromUri(Uri.fromFile(file)))
        exo.prepare()
        exo.playWhenReady = true
        acceptEnded = true
        playerView.visibility = View.VISIBLE
        holdScreen(true)
        ui.postDelayed({ finishItem(token) }, limitMs.coerceIn(1_000L, 3_600_000L))
    }

    private fun ensurePlayer(): ExoPlayer {
        player?.let { return it }
        val loadControl = DefaultLoadControl.Builder()
            .setBufferDurationsMs(5_000, 15_000, 500, 1_000)
            .setBackBuffer(0, false)
            .setTargetBufferBytes(6 * 1024 * 1024)
            .build()
        val created = ExoPlayer.Builder(this)
            .setLoadControl(loadControl)
            .build()
        created.addListener(playerListener)
        playerView.player = created
        player = created
        return created
    }

    private fun showNeedsSetup() {
        playingItem = null
        showIdle(getString(R.string.idle_setup), showButton = true)
    }

    private fun showIdle(message: String, showButton: Boolean) {
        acceptEnded = false
        player?.pause()
        playerView.visibility = View.GONE
        releaseStill()
        still.visibility = View.GONE
        blackout.visibility = View.GONE
        idle.visibility = View.VISIBLE
        idleMessage.text = message
        settingsButton.visibility = if (showButton) View.VISIBLE else View.GONE
        if (showButton) settingsButton.requestFocus()
    }

    private fun showStatus(text: String) {
        if (powerMode == "blackout") return
        statusView.text = text
        statusView.visibility = View.VISIBLE
        statusUi.removeCallbacks(statusTimeout)
        statusUi.postDelayed(statusTimeout, 8_000)
    }

    private fun hideStatus() {
        statusUi.removeCallbacks(statusTimeout)
        statusView.visibility = View.GONE
    }

    private fun releaseStill() {
        still.setImageDrawable(null)
        val old = bitmap
        bitmap = null
        old?.recycle()
    }

    private fun targetSize(): Pair<Int, Int> {
        val metrics = resources.displayMetrics
        return ImageSizing.targetPixels(metrics.widthPixels, metrics.heightPixels, lowMemory())
    }

    private fun lowMemory(): Boolean {
        val manager = getSystemService(ActivityManager::class.java)
        return manager.isLowRamDevice || manager.memoryClass <= 256
    }

    private fun hideSystemUi() {
        WindowCompat.setDecorFitsSystemWindows(window, false)
        val controller = WindowInsetsControllerCompat(window, window.decorView)
        controller.hide(WindowInsetsCompat.Type.systemBars())
        controller.systemBarsBehavior = WindowInsetsControllerCompat.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE
    }

    companion object {
        const val EXTRA_BLACKOUT = "signage_blackout"
        const val EXTRA_WAKE = "signage_wake"

        @Volatile
        var resumed: Boolean = false
    }
}
