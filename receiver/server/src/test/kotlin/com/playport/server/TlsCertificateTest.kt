package com.playport.server

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotEquals
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.net.InetAddress
import java.security.cert.X509Certificate

/** The certificate the receiver makes for itself, on a box without a name of its own (review 2026-12-22). */
class TlsCertificateTest {
    @get:Rule val temporary = TemporaryFolder()

    private fun serial(address: String) = TlsCertificate.loadOrCreate(temporary.root.toPath(), listOf(InetAddress.getByName(address)))
        .let { (it.keyStore.getCertificate(it.alias) as X509Certificate).serialNumber }

    @Test fun oneCertificateForAllStartsUntilTheAddressChanges() {
        val first = serial("100.96.0.1")
        assertEquals("a browser that was told to go on need not be told again", first, serial("100.96.0.1"))
        val moved = serial("192.168.8.1")
        assertNotEquals("the address is in the certificate", first, moved)
        assertEquals(moved, serial("192.168.8.1"))
    }
}
