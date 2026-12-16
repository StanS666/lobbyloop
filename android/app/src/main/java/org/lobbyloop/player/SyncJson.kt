package org.lobbyloop.player

import org.json.JSONObject

fun parseSync(body: String): SyncPayload {
    val root = JSONObject(body)
    val power = root.optJSONObject("power") ?: JSONObject()
    val scheduleJson = power.optJSONArray("schedule")
    val schedule = mutableListOf<DayPower>()
    if (scheduleJson != null) {
        for (index in 0 until scheduleJson.length()) {
            val day = scheduleJson.optJSONObject(index) ?: continue
            schedule += DayPower(
                weekday = day.optInt("weekday"),
                enabled = day.optBoolean("enabled"),
                onTime = day.optStringOrNull("on_time"),
                offTime = day.optStringOrNull("off_time"),
            )
        }
    }
    val itemsJson = root.optJSONArray("items")
    val items = mutableListOf<Slide>()
    if (itemsJson != null) {
        for (index in 0 until itemsJson.length()) {
            val item = itemsJson.optJSONObject(index) ?: continue
            val days = mutableListOf<Int>()
            val weekdays = item.optJSONArray("weekdays")
            if (weekdays != null) {
                for (day in 0 until weekdays.length()) days += weekdays.optInt(day)
            }
            items += Slide(
                itemId = item.optString("item_id"),
                mediaId = item.optString("media_id"),
                kind = item.optString("kind"),
                name = item.optString("name"),
                url = item.optString("url"),
                sha256 = item.optString("sha256"),
                sizeBytes = item.optLong("size_bytes"),
                durationSec = item.optIntOrNull("duration_sec"),
                durationMs = item.optLongOrNull("duration_ms"),
                exclusive = item.optBoolean("exclusive"),
                startDate = item.optStringOrNull("start_date"),
                endDate = item.optStringOrNull("end_date"),
                windowStart = item.optStringOrNull("window_start"),
                windowEnd = item.optStringOrNull("window_end"),
                weekdays = days,
                playlistStart = item.optStringOrNull("playlist_start"),
                playlistEnd = item.optStringOrNull("playlist_end"),
            )
        }
    }
    val commandsJson = root.optJSONArray("commands")
    val commands = mutableListOf<PlayerCommand>()
    if (commandsJson != null) {
        for (index in 0 until commandsJson.length()) {
            val command = commandsJson.optJSONObject(index) ?: continue
            commands += PlayerCommand(command.optLong("id"), command.optString("type"))
        }
    }
    return SyncPayload(
        screenId = root.optString("screen_id"),
        screenName = root.optString("screen_name"),
        timezone = root.optString("timezone", "Asia/Shanghai"),
        serverTime = root.optString("server_time"),
        revision = root.optString("revision"),
        pollIntervalSec = root.optInt("poll_interval_sec", 60),
        defaultImageDuration = root.optInt("default_image_duration", 10),
        power = PowerState(
            mode = power.optString("mode", "play"),
            source = power.optString("source", "schedule"),
            blackoutEnabled = if (power.has("blackout_enabled")) power.optBoolean("blackout_enabled") else true,
            schedule = schedule,
        ),
        commands = commands,
        items = items,
    )
}

private fun JSONObject.optStringOrNull(key: String): String? {
    if (!has(key) || isNull(key)) return null
    val value = optString(key, "")
    return value.ifBlank { null }
}

private fun JSONObject.optIntOrNull(key: String): Int? {
    if (!has(key) || isNull(key)) return null
    return optInt(key)
}

private fun JSONObject.optLongOrNull(key: String): Long? {
    if (!has(key) || isNull(key)) return null
    return optLong(key)
}

/** User-facing connection errors. OkHttp's own text is English and stays out of the UI. */
fun friendlyConnection(error: Throwable): String {
    val text = (error.message ?: "").lowercase()
    return when {
        "401" in text -> "访问令牌不正确"
        "404" in text -> "服务器上没有这个屏幕编号"
        "timeout" in text || "failed to connect" in text || "unable to resolve" in text || "connection refused" in text ->
            "连不上服务器。请核对服务器的局域网地址和端口（默认 8780）"
        else -> "没有连上。请核对服务器地址"
    }
}
