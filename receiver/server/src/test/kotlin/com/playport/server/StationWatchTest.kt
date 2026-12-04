package com.playport.server

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class StationWatchTest {
    private val arp = """
        IP address       HW type     Flags       HW address            Mask     Device
        100.96.0.20      0x1         0x0         00:00:00:00:00:00     *        br-lan
        100.96.0.150     0x1         0x2         02:00:00:00:00:A4     *        br-lan
        100.96.0.151     0x1         0x2         02:00:00:00:00:b7     *        br-lan
    """.trimIndent()

    private fun dump(vararg stations: String) =
        stations.joinToString("") { "Station $it (on wlan0)\n\tinactive time:\t0 ms\n" }

    private val phone = "02:00:00:00:00:a4"
    private val car = "02:00:00:00:00:b7"

    private class Station(var dump: String?) {
        var reads = 0
    }

    private fun watch(station: Station, ap: String? = "wlan0", table: () -> String? = { arp }) =
        StationWatch({ ap }, arp = table, stations = { interfaceName ->
            assertEquals("wlan0", interfaceName)
            station.reads++
            station.dump
        })

    @Test fun aPhoneMissingThreeChecksInARowHasLeft() {
        val station = Station(dump(car, phone))
        val watch = watch(station).apply { watch("100.96.0.150") }
        assertFalse(watch.gone())
        assertEquals(phone, watch.address)
        station.dump = dump(car)
        assertFalse(watch.gone())
        assertFalse(watch.gone())
        assertTrue("three checks without it", watch.gone())
    }

    @Test fun aPhoneBackInTimeStartsTheCountAgain() {
        val station = Station(dump(phone))
        val watch = watch(station).apply { watch("100.96.0.150") }
        assertFalse(watch.gone())
        station.dump = dump()
        assertFalse(watch.gone())
        assertFalse(watch.gone())
        station.dump = dump(phone.uppercase())
        assertFalse(watch.gone())
        station.dump = dump()
        assertFalse(watch.gone())
        assertFalse(watch.gone())
        assertTrue(watch.gone())
    }

    @Test fun aPhoneNeverSeenInTheListIsNotMissed() {
        // Another access point than the phone's, say: no evidence that it left.
        val watch = watch(Station(dump(car))).apply { watch("100.96.0.150") }
        repeat(10) { assertFalse(watch.gone()) }
    }

    @Test fun aListThatCannotBeReadIsNoEvidence() {
        val station = Station(dump(phone))
        val watch = watch(station).apply { watch("100.96.0.150") }
        assertFalse(watch.gone())
        station.dump = dump()
        assertFalse(watch.gone())
        assertFalse(watch.gone())
        station.dump = null   // iw failed or timed out
        assertFalse(watch.gone())
        station.dump = dump()
        assertFalse("the count began again", watch.gone())
        assertFalse(watch.gone())
        assertTrue(watch.gone())
    }

    @Test fun nothingIsCheckedWithoutAnAccessPointASessionOrAnAddress() {
        val station = Station(dump())
        val noAccessPoint = watch(station, ap = null).apply { watch("100.96.0.150") }
        repeat(5) { assertFalse(noAccessPoint.gone()) }
        val noSession = watch(station)
        repeat(5) { assertFalse(noSession.gone()) }
        // An incomplete ARP entry, an unknown peer or an unreadable table: no address, nothing to watch.
        val incomplete = watch(station).apply { watch("100.96.0.20") }
        val unknown = watch(station).apply { watch("100.96.0.99") }
        val unreadable = watch(station, table = { null }).apply { watch("100.96.0.150") }
        repeat(5) { assertFalse(incomplete.gone() || unknown.gone() || unreadable.gone()) }
        assertNull(unreadable.address)
        assertEquals("the station list was never read", 0, station.reads)
    }

    @Test fun theAddressIsLookedUpUntilTheArpTableHasIt() {
        var table: String? = null
        val station = Station(dump(phone))
        val watch = watch(station, table = { table }).apply { watch("100.96.0.150") }
        assertFalse(watch.gone())
        assertNull(watch.address)
        table = arp
        assertFalse(watch.gone())
        assertEquals(phone, watch.address)
    }

    @Test fun theAccessPointIsAskedForAtEachSessionsStart() {
        // The receiver starts before the Wi-Fi is up; the supervisor names the access point once it is.
        var named: String? = null
        val station = Station(dump(phone))
        val watch = StationWatch({ named }, arp = { arp }, stations = { station.reads++; station.dump })
        watch.watch("100.96.0.150")
        repeat(3) { assertFalse(watch.gone()) }
        assertEquals(0, station.reads)
        named = "wlan0"
        assertFalse("still the session that began without it", watch.gone())
        watch.watch("100.96.0.150")
        assertFalse(watch.gone())
        assertEquals(1, station.reads)
        named = "wlan0; reboot"   // not an interface name: ignored
        watch.watch("100.96.0.150")
        assertFalse(watch.gone())
        assertEquals(1, station.reads)
    }

    @Test fun theAccessPointComesFromTheEnvironmentOrTheSupervisorsFile() {
        assertNull(StationWatch.fromEnvironment(emptyMap())())
        assertEquals("wlan0", StationWatch.fromEnvironment(mapOf("CARPLAY_AP_INTERFACE" to "wlan0"))())
        val file = java.io.File.createTempFile("ap-interface", "")
        try {
            val read = StationWatch.fromEnvironment(mapOf("CARPLAY_AP_INTERFACE_FILE" to file.path))
            assertEquals("", read())
            file.writeText("wlan0\n")
            assertEquals("wlan0", read())
            file.delete()
            assertNull(read())
        } finally {
            file.delete()
        }
    }

    @Test fun aNewSessionIsWatchedAfresh() {
        val station = Station(dump(phone, car))
        val watch = watch(station).apply { watch("100.96.0.150") }
        assertFalse(watch.gone())
        station.dump = dump(car)
        assertFalse(watch.gone())
        assertFalse(watch.gone())
        watch.watch("100.96.0.151")   // the next session, from the other address
        assertEquals(null, watch.address)
        station.dump = dump(phone)
        assertFalse(watch.gone())
        assertEquals(car, watch.address)
        assertFalse("never seen yet", watch.gone())
        watch.watch(null)
        station.dump = dump()
        repeat(5) { assertFalse(watch.gone()) }
    }
}
