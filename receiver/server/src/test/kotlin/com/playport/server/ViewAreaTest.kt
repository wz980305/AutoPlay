package com.playport.server

import kotlinx.serialization.json.Json
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** View areas (2026-10-14): the page's window shapes, switched without reconnecting CarPlay. */
class ViewAreaTest {
    private val windowed = ViewArea(1280, 996)
    private val full = ViewArea(1920, 1080)

    @Test
    fun areasMustFitTheStream() {
        assertNull(DisplayState.validateAreas(1920, 1080, listOf(full, windowed), 1))
        assertNotNull(DisplayState.validateAreas(1280, 996, listOf(full, windowed), 0))
        assertNotNull(DisplayState.validateAreas(1920, 1080, listOf(full, ViewArea(1281, 996)), 0))
        assertNotNull(DisplayState.validateAreas(1920, 1080, listOf(full, windowed), 2))
        assertNull(DisplayState.validateAreas(1920, 1080, List(DisplayState.MAX_AREAS) { windowed }, 0))
        assertNotNull(DisplayState.validateAreas(1920, 1080, List(DisplayState.MAX_AREAS + 1) { windowed }, 0))
    }

    @Test
    fun onlyTheAreaInUseMayChangeWithoutReconnecting() {
        val display = DisplayState(1920, 1080, 30, 100, true, listOf(windowed, full), 0)
        assertTrue(display.sameStream(1920, 1080, 30, 100, true, listOf(windowed, full)))
        assertFalse(display.sameStream(1920, 1080, 30, 100, false, listOf(windowed, full)))
        assertFalse(display.sameStream(1920, 1080, 30, 100, true, listOf(windowed)))
        display.useArea(1)
        assertEquals(1, display.area)
        display.useArea(7)
        assertEquals(1, display.area)
    }

    @Test
    fun theSizeIsTheStreamsPhysicalWidth() {
        assertEquals("standard, with or without areas", 250, DisplayState(1920, 1080, 30, 100, true, listOf(windowed, full), 0).physicalWidthMm())
        assertEquals(250, DisplayState(1280, 996, 30, 100).physicalWidthMm())
        assertEquals(listOf(200, 250, 300), listOf(115, 100, 85).map { DisplayState(1280, 720, 30, it).physicalWidthMm() })
        assertEquals("an unknown value is standard", 250, DisplayState(1280, 720, 30, 90).physicalWidthMm())
        assertEquals("portrait: the long side has the size", 140, DisplayState(720, 1280, 30, 100).physicalWidthMm())
    }

    @Test
    fun theSmallestSizeOf180IsNowSmall() {
        // 「更小」 went in 1.8.1 (the owner, 2026-12-15). A box that saved it, or a page from before that sends it, gets
        // 「小」: what the box reports is always one of the three the page offers.
        val saved = DisplayState(1184, 920, 60, 75, realWidthMm = 205)
        assertEquals(85, saved.uiScale)
        assertEquals("as 「小」: 1.2 times the window", 246, saved.physicalWidthMm())
        assertEquals("and without a window's width, 「小」's 300 mm", 300, DisplayState(1280, 720, 30, 75).physicalWidthMm())
        assertTrue("an older page still sending it changes nothing", saved.sameStream(1184, 920, 60, 75, false, emptyList(), 205))
        val display = DisplayState(1184, 920, 60, 100)
        display.update(1184, 920, 60, 75, false)
        assertEquals(85, display.uiScale)
        display.defer(DisplayRequest(1184, 920, 60, 75, defer = true))
        assertEquals(85, display.forNextStart().uiScale)
        assertEquals(listOf(115, 100, 85, 85, 100), listOf(115, 100, 85, 75, 90).map(DisplayState::sizeOf))
        assertEquals(setOf(115, 100, 85), DisplayState.SIZE_FACTOR.keys)
        assertEquals(setOf(115, 100, 85), DisplayState.SIZE_MM.keys)
    }

    @Test
    fun withTheWindowsRealWidthCarPlayDrawsAtItsOwnSize() {
        // The Model 3's window, 773 CSS px: 205 mm as the page rounds it (2026-12-15). Standard is told that width,
        // the others its steps (TESLA.md section 8).
        assertEquals(listOf(164, 205, 246), listOf(115, 100, 85).map {
            DisplayState(1184, 920, 60, it, realWidthMm = 205).physicalWidthMm() })
        assertEquals("the full-width page: 332 mm, not 250", 332, DisplayState(1920, 1002, 60, 100, realWidthMm = 332).physicalWidthMm())
        assertEquals("view areas keep the presets", 250,
            DisplayState(1920, 1080, 30, 100, true, listOf(windowed, full), 0, realWidthMm = 205).physicalWidthMm())
        assertEquals("a width no screen has is not taken", 250, DisplayState(1280, 720, 30, 100, realWidthMm = 5).physicalWidthMm())

        val display = DisplayState(1184, 920, 60, 100)
        assertFalse("a page that gives the width renegotiates once", display.sameStream(1184, 920, 60, 100, false, emptyList(), 205))
        display.update(1184, 920, 60, 100, false, realWidthMm = 205)
        assertTrue(display.sameStream(1184, 920, 60, 100, false, emptyList(), 205))
        assertTrue("an older page leaves it as it is", display.sameStream(1184, 920, 60, 100, false, emptyList()))
        assertEquals(DisplayPrefs(1184, 920, 60, 100, false), display.forNextStart())
        assertEquals(205, display.widthForNextStart())

        val request = Json.decodeFromString(DisplayRequest.serializer(), """{"width":1184,"height":920,"realWidthMm":205}""")
        assertEquals(205, request.realWidthMm)
        assertNull("an older page sends none", Json.decodeFromString(DisplayRequest.serializer(), """{"width":1280,"height":720}""").realWidthMm)
        display.defer(DisplayRequest(1184, 920, 60, 85, defer = true, realWidthMm = 199))
        assertEquals("a waiting change is saved with its own width", 199, display.widthForNextStart())
        assertEquals("the running session keeps its own", 205, display.realWidthMm)
        assertTrue(display.applyPending())
        assertEquals("a waiting change brings its width", 239, display.physicalWidthMm())
    }

    @Test
    fun theRequestAndTheSavedSettingsCarryTheAreas() {
        val request = Json.decodeFromString(DisplayRequest.serializer(),
            """{"width":1920,"height":1080,"fps":30,"uiScale":100,"hevc":true,"areas":[{"width":1280,"height":996},{"width":1920,"height":1080}],"area":1}""")
        assertEquals(listOf(windowed, full), request.areas)
        assertEquals(1, request.area)
        val old = Json.decodeFromString(DisplayRequest.serializer(), """{"width":1280,"height":720}""")
        assertTrue("an older page sends no areas", old.areas.isEmpty())

        val prefs = DisplayPrefs(1920, 1080, 30, 100, true, listOf(windowed, full), 1)
        val json = Json { encodeDefaults = true }
        assertEquals(prefs, json.decodeFromString(DisplayPrefs.serializer(), json.encodeToString(DisplayPrefs.serializer(), prefs)))
        assertTrue("an older config.json has no areas",
            json.decodeFromString(DisplayPrefs.serializer(), """{"width":1280,"height":720}""").areas.isEmpty())
    }

    @Test
    fun aChangeThatCanWaitIsTakenUpWhenTheSessionEnds() {
        val display = DisplayState(1280, 996, 60, 100, false)
        val sharper = Json.decodeFromString(DisplayRequest.serializer(),
            """{"width":1920,"height":1140,"fps":60,"hevc":true,"defer":true,"reason":"quality"}""")
        assertTrue(sharper.defer)
        display.defer(sharper)
        assertEquals("the running session keeps what the phone was told", 1280, display.width)
        assertTrue(display.applyPending())
        assertEquals(listOf(1920, 1140, 60), listOf(display.width, display.height, display.fps))
        assertTrue(display.hevc)
        assertNull(display.pending)
        assertFalse("nothing left to take up", display.applyPending())

        display.defer(sharper.copy(width = 1280, height = 996))
        display.update(1920, 1080, 30, 100, false)
        assertNull("a change that could not wait replaces the waiting one", display.pending)
        assertFalse(display.applyPending())
        assertEquals(1920, display.width)

        display.defer(sharper.copy(width = 7))
        assertFalse("a bad waiting change is dropped", display.applyPending())
        assertEquals(1920, display.width)
    }

    @Test
    fun aWaitingChangeIsWhatTheNextStartUses() {
        val display = DisplayState(1280, 720, 30, 100, false)
        assertEquals(DisplayPrefs(1280, 720, 30, 100, false), display.forNextStart())
        display.defer(DisplayRequest(1372, 1260, 30, 100, hevc = true, defer = true, reason = "quality"))
        assertEquals("the box may lose power before the session ends", DisplayPrefs(1372, 1260, 30, 100, true),
            display.forNextStart())
        assertEquals("the running session keeps its own", 1280, display.width)
        display.defer(DisplayRequest(1920, 1080, 30, 100, areas = listOf(full, windowed), area = 1, defer = true))
        assertEquals(DisplayPrefs(1920, 1080, 30, 100, false, listOf(full, windowed), 1), display.forNextStart())
    }
}
