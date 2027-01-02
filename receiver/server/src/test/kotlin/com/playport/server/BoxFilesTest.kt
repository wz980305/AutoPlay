package com.playport.server

import java.nio.file.Files
import java.nio.file.Path
import java.nio.file.attribute.FileTime
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

/** What the receiver reads of the files the box's Python programs keep, in the form those write them. */
class BoxFilesTest {
    private val dir = Files.createTempDirectory("autoplay-box-files")
    private val a = "02:00:00:00:00:0A"
    private val b = "02:00:00:00:00:0B"
    private val c = "02:00:00:00:00:0C"
    private val files = BoxFiles(dir.resolve("status.json"), dir.resolve("phone-presence.json"), dir.resolve("release-request.json")) { "this-boot" }
    private var written = 1_000L

    @After fun clean() { dir.toFile().deleteRecursively() }

    private fun write(name: String, text: String): Path =
        Files.writeString(dir.resolve(name), text).also { Files.setLastModifiedTime(it, FileTime.fromMillis(written++)) }

    @Test fun nothingThereSaysNothing() {
        assertEquals(BoxNote(), files.status())
        assertNull(files.phones())
        assertNull(files.release())
        assertNull(files.granted(0))
        assertEquals(BoxNote(), BoxFiles(null, null, null).status())
    }

    @Test fun whatKeepsTheBoxFromInviting() {
        fun lacks(identity: String, bluetooth: String): String? {
            write("status.json", """{"identity":{"state":"$identity"},"bluetooth":{"state":"$bluetooth","reason":"powering"},"mode":"openwrt"}""")
            return files.status().lacks
        }
        assertEquals("identity", lacks("missing", "on"))
        assertEquals("what has to be done first", "identity", lacks("missing", "failed"))
        assertEquals("bluetooth", lacks("provided", "starting"))
        assertEquals("bluetooth-failed", lacks("provided", "failed"))
        assertNull(lacks("provided", "on"))
        assertNull("not known yet", lacks("provided", "unknown"))
    }

    @Test fun theWifiAddressesOfTheAddedIPhones() {
        assertEquals(emptySet<String>(), files.wifiAddresses())
        // As phone-presence.py writes them: per network, twelve digits. One that was deleted is not looked for, and one
        // that has not used CarPlay on the box yet has none.
        write("phone-presence.json", """{"paired":["$a","$b"],"last_phone":"$a","phones":{
            |"$a":{"networks":{"100.96.0.0/24":{"ip":"100.96.0.150","mac":"0200000000A1"},"192.168.8.0/24":{"ip":"192.168.8.20","mac":"02:00:00:00:00:a2"}},"controller":"x"},
            |"$b":{},
            |"$c":{"networks":{"100.96.0.0/24":{"ip":"100.96.0.151","mac":"0200000000c1"}}}}}""".trimMargin())
        assertEquals(setOf("02:00:00:00:00:a1", "02:00:00:00:00:a2"), files.wifiAddresses())
        write("phone-presence.json", """{"paired":["$a"],"phones":{"$a":{"networks":{"n":{"mac":"not one"}}}}}""")
        assertEquals(emptySet<String>(), files.wifiAddresses())
    }

    @Test fun heatAndUpdates() {
        write("status.json", """{"system":{"state":"ok","temp_c":71},"slowed":true,"update":{"state":"available","reason":"1.8.5"}}""")
        assertEquals(BoxNote(hot = true, update = "available"), files.status())
        write("status.json", """{"system":{"state":"ok","temp_c":71},"slowed":false,"update":{"state":"installing"}}""")
        assertEquals(BoxNote(update = "installing"), files.status())
        write("status.json", """{"update":{"state":"current","reason":"1.8.5"}}""")
        assertEquals(BoxNote(), files.status())
        write("status.json", "{cut off")
        assertEquals("a file that cannot be read", BoxNote(), files.status())
    }

    @Test fun phonesInTheOrderTheyAreCalled() {
        write("phone-presence.json", """{"paired":["$a","$b","$c"],"names":{"$a":"Anna's iPhone","$b":"","$c":"$c"},"phones":{"$c":{}},"last_phone":"$b"}""")
        assertEquals("the last one used, those seen on the Wi-Fi, the rest; a phone without a name is an iPhone",
            listOf(b to "iPhone", c to "iPhone", a to "Anna's iPhone"), files.phones()!!.map { it.address to it.name })
        write("phone-presence.json", """{"phones":{"$c":{}},"last_phone":"$c"}""")
        assertNull("Bluetooth has not been asked yet: that is not nobody", files.phones())
        write("phone-presence.json", """{"paired":[]}""")
        assertEquals(emptyList<BoxFiles.Phone>(), files.phones())
    }

    @Test fun whatTheBoxsPageAskedFor() {
        write("release-request.json", """{"id":"1f","until":12.5}""")
        assertEquals(BoxFiles.Release("1f", 12_500), files.release())
        write("release-request.json", """{"id":"2f","until":null}""")
        assertEquals("until it is asked for", BoxFiles.Release("2f", null), files.release())
        write("pairing-request.json", """{"phone":"$b","boot":"this-boot","expires":100.0}""")
        assertEquals(b, files.granted(99_999))
        assertNull(files.granted(100_000))
        write("pairing-request.json", """{"phone":"$b","boot":"another","expires":100.0}""")
        assertNull("from before the power was cut", files.granted(5))
    }
}
