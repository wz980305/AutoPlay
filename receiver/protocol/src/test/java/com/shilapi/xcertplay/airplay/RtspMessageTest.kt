package com.shilapi.xcertplay.airplay

import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Test

/** The control channel's framing, and what it refuses since the review of 2026-12-04. */
class RtspMessageTest {
    private fun bytes(text: String) = text.toByteArray(Charsets.US_ASCII)

    private fun refused(text: String, body: ByteArray = ByteArray(0)) {
        try {
            RtspMessage.parseMessages(bytes(text) + body)
            fail("parsed: ${text.take(60)}")
        } catch (_: RtspMessage.FramingException) {
        }
    }

    @Test
    fun parsesWholeMessagesAndKeepsWhatIsCutOff() {
        val parsed = RtspMessage.parseMessages(
            bytes("GET /info RTSP/1.0\r\nCSeq: 1\r\n\r\nPOST /command RTSP/1.0\r\nContent-Length: 3\r\n\r\nabcSETUP rtsp"),
        )
        assertEquals(listOf("GET", "POST"), parsed.messages.map { it.method })
        assertEquals("1", parsed.messages[0].headers["cseq"])
        assertArrayEquals(bytes("abc"), parsed.messages[1].body)
        assertArrayEquals(bytes("SETUP rtsp"), parsed.rest)
    }

    @Test
    fun waitsForTheRestOfABody() {
        val partial = bytes("POST /feedback RTSP/1.0\r\nContent-Length: 10\r\n\r\nabc")
        val parsed = RtspMessage.parseMessages(partial)
        assertTrue(parsed.messages.isEmpty())
        assertArrayEquals(partial, parsed.rest)
    }

    @Test
    fun aHeaderWithoutEndIsBufferedOnlyUpToTheLimit() {
        val partial = "GET /info RTSP/1.0\r\nX: " + "a".repeat(RtspMessage.MAX_HEAD - 40)
        assertEquals(0, RtspMessage.parseMessages(bytes(partial)).messages.size)
        refused(partial + "a".repeat(100))
        refused("GET /info RTSP/1.0\r\nX: " + "a".repeat(RtspMessage.MAX_HEAD) + "\r\n\r\n")
    }

    @Test
    fun aContentLengthIsANumberUpToTheLimit() {
        val atLimit = RtspMessage.parseMessages(bytes("POST /command RTSP/1.0\r\nContent-Length: ${RtspMessage.MAX_BODY}\r\n\r\n"))
        assertTrue(atLimit.messages.isEmpty())   // waits for the body
        refused("POST /command RTSP/1.0\r\nContent-Length: ${RtspMessage.MAX_BODY + 1}\r\n\r\n")
        refused("POST /command RTSP/1.0\r\nContent-Length: 2147483647\r\n\r\n")   // overflowed the body's end
        refused("POST /command RTSP/1.0\r\nContent-Length: 99999999999999999999\r\n\r\n")
        refused("POST /command RTSP/1.0\r\nContent-Length: -5\r\n\r\nabc")
        refused("POST /command RTSP/1.0\r\nContent-Length: twelve\r\n\r\nabc")
    }

    @Test
    fun theRefusalStatusHasItsName() {
        val request = RtspMessage.parseMessages(bytes("SETUP rtsp://x RTSP/1.0\r\nCSeq: 7\r\n\r\n")).messages.single()
        val wire = String(RtspMessage.buildResponse(request, RtspMessage.Response(status = 470)), Charsets.US_ASCII)
        assertTrue(wire, wire.startsWith("RTSP/1.0 470 Connection Authorization Required\r\n"))
        assertTrue(wire.contains("CSeq: 7\r\n"))
    }

    @Test
    fun onlyPairingAndInformationComeBeforePairVerify() {
        for ((method, path) in listOf("SETUP" to "rtsp://10.0.0.1/123", "RECORD" to "rtsp://10.0.0.1/123",
            "POST" to "/command", "POST" to "/feedback", "POST" to "/COMMAND")) {
            assertTrue("$method $path", needsPairing(method, path))
        }
        for ((method, path) in listOf("GET" to "/info", "POST" to "/info", "POST" to "/pair-setup",
            "POST" to "/pair-verify", "POST" to "/auth-setup", "TEARDOWN" to "rtsp://10.0.0.1/123", "GET" to "/command")) {
            assertFalse("$method $path", needsPairing(method, path))
        }
    }
}
