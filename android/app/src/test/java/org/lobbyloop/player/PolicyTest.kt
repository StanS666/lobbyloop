package org.lobbyloop.player

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.time.ZoneId
import java.time.ZonedDateTime

class PolicyTest {
    private val zone = ZoneId.of("Asia/Shanghai")

    @Test
    fun windowsMatchTheServerRules() {
        assertTrue(PlaylistPolicy.timeInWindow("09:00", null, null))
        assertTrue(PlaylistPolicy.timeInWindow("10:00", "10:00", "10:00"))
        assertTrue(PlaylistPolicy.timeInWindow("12:00", "10:00", "18:00"))
        assertFalse(PlaylistPolicy.timeInWindow("18:00", "10:00", "18:00"))
        assertTrue(PlaylistPolicy.timeInWindow("01:00", "22:00", "06:00"))
        assertFalse(PlaylistPolicy.timeInWindow("12:00", "22:00", "06:00"))
        assertTrue(PlaylistPolicy.dateInRange("2026-12-25", "2026-12-25", "2026-12-26"))
        assertFalse(PlaylistPolicy.dateInRange("2026-12-27", "2026-12-25", "2026-12-26"))
    }

    @Test
    fun exclusiveItemHidesTheDailyOne() {
        val daily = slide(exclusive = false, name = "日常")
        val holiday = slide(exclusive = true, name = "春节")
        val visible = PlaylistPolicy.visibleItems(listOf(daily, holiday), "2026-11-12", "15:00", 3)
        assertEquals(listOf("春节"), visible.map { it.name })
    }

    @Test
    fun weekdayAndPowerSchedule() {
        val closedWeekend = slide(weekdays = listOf(5, 6))
        assertFalse(PlaylistPolicy.isItemActive(closedWeekend, "2026-11-12", "15:00", 3))
        val days = (0..6).map { DayPower(it, enabled = it == 3, onTime = "10:00", offTime = "21:00") }
        assertTrue(PlaylistPolicy.schedulePlaying(days, 3, "12:00"))
        assertFalse(PlaylistPolicy.schedulePlaying(days, 3, "22:00"))
        assertTrue(PlaylistPolicy.schedulePlaying(days, 0, "22:00"))
    }

    @Test
    fun offlineOverrideSticksButScheduleRecomputes() {
        val payload = payload(mode = "blackout", source = "override", blackout = true)
        assertEquals("blackout", PlaylistPolicy.offlineMode(payload, at(2026, 11, 12, 12, 0)))
        val scheduled = payload(mode = "play", source = "schedule", blackout = true, on = "10:00", off = "21:00")
        assertEquals("blackout", PlaylistPolicy.offlineMode(scheduled, at(2026, 11, 12, 22, 0)))
        assertEquals("play", PlaylistPolicy.offlineMode(scheduled, at(2026, 11, 12, 12, 0)))
        val noBlackout = payload(mode = "play", source = "schedule", blackout = false, on = "10:00", off = "21:00")
        assertEquals("play", PlaylistPolicy.offlineMode(noBlackout, at(2026, 11, 12, 22, 0)))
    }

    @Test
    fun imageDurationAndVideoPassThrough() {
        assertEquals(10, PlaylistPolicy.playDurationSec(slide(kind = "image", durationSec = null), 10))
        assertEquals(12, PlaylistPolicy.playDurationSec(slide(kind = "image", durationSec = 12), 10))
        assertNull(PlaylistPolicy.playDurationSec(slide(kind = "video", durationSec = null), 10))
    }

    @Test
    fun nextOnAndClockSkewAndSampleSize() {
        val morning = ZonedDateTime.of(2026, 11, 12, 9, 0, 0, 0, zone)
        val days = (0..6).map { DayPower(it, true, "10:00", "21:00") }
        val next = PlaylistPolicy.nextOnEpochMillis(days, morning.toInstant().toEpochMilli(), "Asia/Shanghai")
        val expected = ZonedDateTime.of(2026, 11, 12, 10, 0, 0, 0, zone).toInstant().toEpochMilli()
        assertEquals(expected, next)
        val afternoon = ZonedDateTime.of(2026, 11, 12, 11, 0, 0, 0, zone)
        val friday = ZonedDateTime.of(2026, 11, 13, 10, 0, 0, 0, zone).toInstant().toEpochMilli()
        assertEquals(friday, PlaylistPolicy.nextOnEpochMillis(days, afternoon.toInstant().toEpochMilli(), "Asia/Shanghai"))

        val clock = PlaylistPolicy.wallClock(morning.toInstant().toEpochMilli(), "Asia/Shanghai")
        assertEquals("2026-11-12", clock.date)
        assertEquals("09:00", clock.time)
        assertEquals(3, clock.weekday)
        assertEquals(0L, PlaylistPolicy.clockSkewMinutes(morning.toOffsetDateTime().toString(), morning.toInstant().toEpochMilli()))

        assertEquals(4, ImageSizing.sampleSize(7680, 4320, 1920, 1080))
        assertEquals(2, ImageSizing.sampleSize(3840, 2160, 1920, 1080))
        assertEquals(1, ImageSizing.sampleSize(1920, 1080, 1920, 1080))
        assertEquals(1920 to 1080, ImageSizing.targetPixels(3840, 2160, lowMemory = true))
    }

    @Test
    fun evictionDropsUnkeptFirst() {
        val entries = listOf(
            CacheEntry("keep", 100, 1, keep = true),
            CacheEntry("old", 50, 1, keep = false),
            CacheEntry("new", 50, 5, keep = false),
        )
        assertEquals(listOf("old"), planEviction(entries, incoming = 0, maxBytes = 160))
        assertEquals(emptyList<String>(), planEviction(entries, incoming = 0, maxBytes = 200))
    }

    @Test
    fun parseSyncAndFriendlyErrors() {
        val json = """
            {"screen_id":"main","timezone":"Asia/Shanghai","server_time":"2026-11-12T12:00:00+08:00",
             "revision":"abc","poll_interval_sec":60,"default_image_duration":10,
             "power":{"mode":"play","source":"schedule","blackout_enabled":true,
               "schedule":[{"weekday":3,"enabled":true,"on_time":"10:00","off_time":"21:00"}]},
             "commands":[{"id":4,"type":"local_sleep"}],
             "items":[{"item_id":"i","media_id":"m","kind":"image","name":"大堂","url":"/api/tv/media/m",
               "sha256":"zz","size_bytes":12,"duration_sec":null,"duration_ms":null,"exclusive":false,
               "window_start":"10:00","window_end":"18:00","weekdays":[0,1,2,3,4]}]}
        """.trimIndent()
        val parsed = parseSync(json)
        assertEquals("main", parsed.screenId)
        assertEquals(1, parsed.items.size)
        assertNull(parsed.items[0].durationSec)
        assertEquals(listOf(0, 1, 2, 3, 4), parsed.items[0].weekdays)
        assertEquals("local_sleep", parsed.commands.single().type)
        assertTrue(PlaylistPolicy.isItemActive(parsed.items[0], "2026-11-12", "12:00", 3))
        assertEquals("访问令牌不正确", friendlyConnection(RuntimeException("HTTP 401")))
        assertTrue(friendlyConnection(RuntimeException("failed to connect")).contains("局域网"))
    }

    private fun at(year: Int, month: Int, day: Int, hour: Int, minute: Int): Long {
        return ZonedDateTime.of(year, month, day, hour, minute, 0, 0, zone).toInstant().toEpochMilli()
    }

    private fun payload(
        mode: String,
        source: String,
        blackout: Boolean,
        on: String? = null,
        off: String? = null,
    ): SyncPayload {
        val schedule = if (on == null) emptyList() else (0..6).map { DayPower(it, true, on, off) }
        return SyncPayload(
            screenId = "main",
            screenName = "默认屏幕",
            timezone = "Asia/Shanghai",
            serverTime = "2026-11-12T12:00:00+08:00",
            revision = "r",
            pollIntervalSec = 60,
            defaultImageDuration = 10,
            power = PowerState(mode, source, blackout, schedule),
            commands = emptyList(),
            items = emptyList(),
        )
    }

    private fun slide(
        exclusive: Boolean = false,
        name: String = "item",
        weekdays: List<Int> = emptyList(),
        kind: String = "image",
        durationSec: Int? = null,
    ) = Slide(
        itemId = name,
        mediaId = name,
        kind = kind,
        name = name,
        url = "/api/tv/media/$name",
        sha256 = "abc",
        sizeBytes = 10,
        durationSec = durationSec,
        durationMs = null,
        exclusive = exclusive,
        startDate = null,
        endDate = null,
        windowStart = null,
        windowEnd = null,
        weekdays = weekdays,
        playlistStart = null,
        playlistEnd = null,
    )
}
