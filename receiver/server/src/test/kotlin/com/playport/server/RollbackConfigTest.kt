package com.playport.server

import kotlinx.serialization.json.Json
import kotlinx.serialization.json.int
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.nio.file.Files

/**
 * config.json and an update that is rolled back (review 2026-12-15). The receivers up to 1.8.0 read the file strictly:
 * one key they do not know and they start with their built-in defaults, the page on port 8080 and no wireless handoff,
 * which is no CarPlay until the next update. The box's launcher rebuilds the top of the file from the keys it knows at
 * every start, but hands "display" on whole. So what this receiver writes inside "display" has to be what 1.8.0 reads.
 */
class RollbackConfigTest {
    @get:Rule val temporary = TemporaryFolder()

    @Test fun displayHoldsOnlyTheKeysTheReleasesBeforeRead() {
        val dir = temporary.root.toPath()
        val display = DisplayState(1184, 920, 60, 100, true, realWidthMm = 205)
        ConfigStore(dir).save(PersistentConfig.of(ServerConfig(identityDir = dir, stateDir = dir), display))
        val written = Json.parseToJsonElement(Files.readString(dir.resolve("config.json"))).jsonObject
        assertEquals("a key added to \"display\" breaks a rollback to 1.8.0: put it at the top (PersistentConfig)",
            setOf("width", "height", "fps", "uiScale", "hevc", "areas", "area"), written.getValue("display").jsonObject.keys)
        assertEquals("the window's width is kept beside it", 205, written.getValue("windowWidthMm").jsonPrimitive.int)
        assertEquals(205, ConfigStore(dir).load()?.toServerDefaults(dir, dir)?.displayRealWidthMm)
    }

    @Test fun aWaitingDisplayIsSavedWithItsWidthBesideIt() {
        val dir = temporary.root.toPath()
        val display = DisplayState(1184, 920, 60, 100, true, realWidthMm = 205)
        display.defer(DisplayRequest(1920, 1080, 60, 100, hevc = true, defer = true, realWidthMm = 332))
        val saved = PersistentConfig.of(ServerConfig(identityDir = dir, stateDir = dir), display)
            .copy(display = display.forNextStart(), windowWidthMm = display.widthForNextStart())
        assertEquals(listOf(1920, 332), listOf(saved.display.width, saved.windowWidthMm))
    }

    @Test fun aNewerReceiversFileIsReadForWhatThisOneKnows() {
        val dir = temporary.root.toPath()
        Files.writeString(dir.resolve("config.json"),
            """{"httpPort":18443,"wireless":true,"aLaterSetting":3,"display":{"width":1184,"height":920,"aLaterKey":{"x":1}}}""")
        val loaded = ConfigStore(dir).load()
        assertNotNull("read strictly, as up to 1.8.0, this file was discarded whole", loaded)
        assertEquals(listOf(18443, 1184), listOf(loaded?.httpPort, loaded?.display?.width))
        assertEquals(true, loaded?.wireless)
    }

    @Test fun anOlderFileHasNoWidth() {
        val dir = temporary.root.toPath()
        Files.writeString(dir.resolve("config.json"), """{"httpPort":18443,"display":{"width":1182,"height":920,"fps":60,"uiScale":100,"hevc":true,"areas":[],"area":0}}""")
        assertEquals(null, ConfigStore(dir).load()?.windowWidthMm)
        assertEquals("then the millimetre presets, as before", 250, DisplayState(1182, 920, 60, 100, true).physicalWidthMm())
    }
}
