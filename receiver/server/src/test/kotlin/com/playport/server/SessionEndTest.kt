package com.playport.server

import java.net.Inet4Address
import java.net.NetworkInterface
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * The launcher waits for the AirPlay port by connecting to it from the box itself at every start
 * (Launcher.awaitAirPlay); the receiver logged that as a CarPlay session that ended, and the diagnostics of
 * 2026-12-05 read as one session more per start (1.7.2).
 */
class SessionEndTest {
    @Test
    fun theBoxsOwnAddressesAreTheProbe() {
        assertTrue(fromThisBox("127.0.0.1"))
        assertTrue(fromThisBox("::1"))
        // An address this machine holds, as the launcher's probe comes from the address the receiver is bound to.
        val own = NetworkInterface.getNetworkInterfaces().toList()
            .flatMap { it.inetAddresses.toList() }
            .firstOrNull { it is Inet4Address && !it.isLoopbackAddress }
        if (own != null) assertTrue(own.hostAddress, fromThisBox(own.hostAddress))
    }

    @Test
    fun onlyTheProbesEndGoesUnsaid() {
        assertFalse("the launcher's probe never went live", endIsSaid(false, "127.0.0.1"))
        assertTrue("a live session is always said", endIsSaid(true, "127.0.0.1"))
        assertTrue("another device that never went live, as before", endIsSaid(false, "192.0.2.17"))
        assertTrue(endIsSaid(true, "192.0.2.17"))
    }

    @Test
    fun anyoneElseIsStillSaid() {
        assertFalse(fromThisBox("192.0.2.17"))   // TEST-NET-1: nobody's own address
        assertFalse(fromThisBox("2001:db8::17"))
        assertFalse(fromThisBox(""))
    }
}
