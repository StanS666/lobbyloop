package org.lobbyloop.player

import java.time.Instant
import java.time.OffsetDateTime
import java.time.ZoneId
import kotlin.math.abs

/**
 * Same wall-clock rules as backend/app/schedule.py.
 * Weekday is Monday=0 … Sunday=6. Windows are half-open [start, end).
 * Empty or equal bounds mean all day. start > end crosses midnight.
 * Dates are inclusive YYYY-MM-DD strings, compared in the server timezone.
 */
object PlaylistPolicy {
    fun timeInWindow(now: String, start: String?, end: String?): Boolean {
        if (start.isNullOrBlank() || end.isNullOrBlank()) return true
        if (start == end) return true
        val current = now.take(5)
        return if (start < end) current >= start && current < end else current >= start || current < end
    }

    fun dateInRange(day: String, start: String?, end: String?): Boolean {
        if (!start.isNullOrBlank() && day < start) return false
        if (!end.isNullOrBlank() && day > end) return false
        return true
    }

    fun isItemActive(item: Slide, date: String, time: String, weekday: Int): Boolean {
        if (!dateInRange(date, item.playlistStart, item.playlistEnd)) return false
        if (!dateInRange(date, item.startDate, item.endDate)) return false
        if (item.weekdays.isNotEmpty() && weekday !in item.weekdays) return false
        return timeInWindow(time, item.windowStart, item.windowEnd)
    }

    fun visibleItems(items: List<Slide>, date: String, time: String, weekday: Int): List<Slide> {
        val active = items.filter { isItemActive(it, date, time, weekday) }
        val exclusive = active.filter { it.exclusive }
        return if (exclusive.isNotEmpty()) exclusive else active
    }

    fun schedulePlaying(days: List<DayPower>, weekday: Int, time: String): Boolean {
        val day = days.firstOrNull { it.weekday == weekday } ?: return true
        if (!day.enabled) return true
        if (day.onTime.isNullOrBlank() || day.offTime.isNullOrBlank()) return true
        if (day.onTime == day.offTime) return true
        return timeInWindow(time, day.onTime, day.offTime)
    }

    /** Images always have a dwell time. A null video duration means play the file once. */
    fun playDurationSec(item: Slide, defaultImage: Int): Int? {
        return if (item.kind == "image") (item.durationSec ?: defaultImage).coerceIn(1, 3600)
        else item.durationSec?.coerceIn(1, 3600)
    }

    fun wallClock(epochMillis: Long, zoneId: String): WallClock {
        val zone = zoneOrShanghai(zoneId)
        val zoned = Instant.ofEpochMilli(epochMillis).atZone(zone)
        return WallClock(
            date = zoned.toLocalDate().toString(),
            time = "%02d:%02d".format(zoned.hour, zoned.minute),
            weekday = zoned.dayOfWeek.value - 1,
        )
    }

    /**
     * While offline, a manual override sticks (we cannot know if the owner cleared it).
     * Otherwise the weekly timetable is recomputed from the device clock.
     * Night blackout only happens when the server has blackout enabled.
     */
    fun offlineMode(payload: SyncPayload, nowMillis: Long = System.currentTimeMillis()): String {
        if (payload.power.source == "override") return payload.power.mode
        val clock = wallClock(nowMillis, payload.timezone)
        val playing = schedulePlaying(payload.power.schedule, clock.weekday, clock.time)
        if (playing) return "play"
        return if (payload.power.blackoutEnabled) "blackout" else "play"
    }

    fun clockSkewMinutes(serverIso: String, deviceEpochMillis: Long): Long? {
        return try {
            val server = OffsetDateTime.parse(serverIso).toInstant().toEpochMilli()
            abs(server - deviceEpochMillis) / 60_000L
        } catch (_: Exception) {
            null
        }
    }

    /** Next strict-future "on" edge within 8 days. Used to schedule a local wake attempt. */
    fun nextOnEpochMillis(days: List<DayPower>, nowMillis: Long, zoneId: String): Long? {
        val zone = zoneOrShanghai(zoneId)
        val now = Instant.ofEpochMilli(nowMillis).atZone(zone)
        var best: Long? = null
        for (offset in 0..7) {
            val day = now.toLocalDate().plusDays(offset.toLong())
            val row = days.firstOrNull { it.weekday == day.dayOfWeek.value - 1 } ?: continue
            val on = row.onTime
            if (!row.enabled || on.isNullOrBlank()) continue
            val parts = on.split(":")
            if (parts.size < 2) continue
            val hour = parts[0].toIntOrNull() ?: continue
            val minute = parts[1].toIntOrNull() ?: continue
            val millis = day.atTime(hour, minute).atZone(zone).toInstant().toEpochMilli()
            if (millis > nowMillis && (best == null || millis < best)) best = millis
        }
        return best
    }

    private fun zoneOrShanghai(zoneId: String): ZoneId {
        return try {
            ZoneId.of(zoneId.ifBlank { "Asia/Shanghai" })
        } catch (_: Exception) {
            ZoneId.of("Asia/Shanghai")
        }
    }
}
