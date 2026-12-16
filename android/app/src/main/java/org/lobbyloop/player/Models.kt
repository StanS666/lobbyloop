package org.lobbyloop.player

/** Playlist rows and power timetable. Kept free of Android types so JVM tests can use them. */
data class Slide(
    val itemId: String,
    val mediaId: String,
    val kind: String,
    val name: String,
    val url: String,
    val sha256: String,
    val sizeBytes: Long,
    val durationSec: Int?,
    val durationMs: Long?,
    val exclusive: Boolean,
    val startDate: String?,
    val endDate: String?,
    val windowStart: String?,
    val windowEnd: String?,
    val weekdays: List<Int>,
    val playlistStart: String?,
    val playlistEnd: String?,
)

data class DayPower(
    val weekday: Int,
    val enabled: Boolean,
    val onTime: String?,
    val offTime: String?,
)

data class PowerState(
    val mode: String,
    val source: String,
    val blackoutEnabled: Boolean,
    val schedule: List<DayPower>,
)

data class PlayerCommand(val id: Long, val type: String)

data class SyncPayload(
    val screenId: String,
    val screenName: String,
    val timezone: String,
    val serverTime: String,
    val revision: String,
    val pollIntervalSec: Int,
    val defaultImageDuration: Int,
    val power: PowerState,
    val commands: List<PlayerCommand>,
    val items: List<Slide>,
)

data class WallClock(val date: String, val time: String, val weekday: Int)
