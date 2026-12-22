package com.shilapi.xcertplay.airplay

import org.junit.After
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.ByteArrayOutputStream
import java.io.InputStream
import java.net.InetAddress
import java.net.ServerSocket
import java.net.Socket
import java.util.concurrent.CopyOnWriteArrayList
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicBoolean

/**
 * A peer that has not passed pair-verify gets the receiver's information and the pairing steps, nothing else
 * (review 2026-12-04): before, a plain SETUP and RECORD started a session for anyone on the hotspot.
 */
class AirPlaySessionGateTest {
    private val loopback = InetAddress.getByName("127.0.0.1")
    private val server = ServerSocket(0, 1, loopback)
    private val client = Socket(loopback, server.localPort).apply { soTimeout = 5_000 }
    private val accepted = server.accept()
    private val active = AtomicBoolean(false)
    private val ended = CountDownLatch(1)
    private val streams = AtomicBoolean(false)
    private val said = CopyOnWriteArrayList<String>()
    @Volatile private var tracing = false

    private val session = AirPlaySession(
        socket = accepted,
        config = AirPlayConfig(
            deviceName = "test",
            deviceId = "02:00:00:00:00:02",
            btMac = "02:00:00:00:00:01",
            sourceVersion = "1.0",
            main = AirPlayDisplayConfig(widthPixels = 800, heightPixels = 480),
        ),
        identity = AirPlayIdentity.generate(),
        pairings = PairingStore(),
        mfi = null,
        listener = object : AirPlaySessionListener {
            override fun onSessionActive(session: AirPlaySession) = active.set(true)
            override fun onSessionEnded(session: AirPlaySession) = ended.countDown()
            override fun onDebugLog(message: String) { said.add(message) }
            override val wantsTraces: Boolean get() = tracing
        },
        media = object : AirPlayMediaHandler {
            override fun onScreen(session: AirPlaySession, type: Int, stream: Map<String, Any?>): Int? {
                streams.set(true)
                return null
            }
        },
    ).apply { start() }

    @After
    fun closeAll() {
        session.close()
        client.close()
        server.close()
    }

    private fun send(method: String, path: String, cseq: Int, body: ByteArray = ByteArray(0)): String {
        val head = "$method $path RTSP/1.0\r\nCSeq: $cseq\r\n" +
            (if (body.isNotEmpty()) "Content-Type: application/x-apple-binary-plist\r\nContent-Length: ${body.size}\r\n" else "") +
            "\r\n"
        client.getOutputStream().apply {
            write(head.toByteArray(Charsets.US_ASCII) + body)
            flush()
        }
        return readResponse(client.getInputStream())
    }

    /** One response: its head, then as many body bytes as its Content-Length says. */
    private fun readResponse(input: InputStream): String {
        val head = ByteArrayOutputStream()
        while (!head.toString(Charsets.US_ASCII).endsWith("\r\n\r\n")) {
            val byte = input.read()
            if (byte < 0) break
            head.write(byte)
        }
        val text = head.toString(Charsets.US_ASCII)
        val length = Regex("(?i)content-length: *(\\d+)").find(text)?.groupValues?.get(1)?.toInt() ?: 0
        input.readNBytes(length)
        return text
    }

    @Test
    fun setupRecordAndCommandsWaitForPairVerify() {
        val setup = BplistCodec.encode(
            linkedMapOf("streams" to listOf(linkedMapOf("type" to 110L)), "timingProtocol" to "None"),
        )
        assertTrue(send("SETUP", "rtsp://127.0.0.1/1", 1, setup).startsWith("RTSP/1.0 470 "))
        assertTrue(send("RECORD", "rtsp://127.0.0.1/1", 2).startsWith("RTSP/1.0 470 "))
        val command = BplistCodec.encode(linkedMapOf("type" to "requestUI"))
        assertTrue(send("POST", "/command", 3, command).startsWith("RTSP/1.0 470 "))
        assertTrue(send("POST", "/feedback", 4).startsWith("RTSP/1.0 470 "))
        assertFalse("RECORD started a session", active.get())
        assertFalse("SETUP opened a stream", streams.get())
        // The receiver's information is still there for anyone, and the connection stays open.
        assertTrue(send("GET", "/info", 5).startsWith("RTSP/1.0 200 "))
    }

    /** The answer to /info is 15 kB, 12 of them the icon: written out in hex twice per connection for a log nobody kept. */
    @Test
    fun messagesAreWrittenOutInHexOnlyForAReader() {
        assertTrue(send("GET", "/info", 1).startsWith("RTSP/1.0 200 "))
        assertTrue("the plain lines stay", said.any { "GET /info" in it })
        assertTrue(said.toString(), said.none { it.startsWith("TRACE") })
        tracing = true
        assertTrue(send("GET", "/info", 2).startsWith("RTSP/1.0 200 "))
        val wire = said.first { "control tx wireHex=" in it }.substringAfter("wireHex=")
        assertTrue(wire, wire.startsWith("RTSP/1.0 200 OK".toByteArray().toHexString()))
    }

    @Test
    fun aHeaderWithoutEndClosesTheConnection() {
        client.getOutputStream().apply {
            write("GET /info RTSP/1.0\r\nX: ".toByteArray(Charsets.US_ASCII))
            write(ByteArray(RtspMessage.MAX_HEAD + 1) { 'a'.code.toByte() })
            flush()
        }
        assertTrue("the session did not end", ended.await(5, TimeUnit.SECONDS))
        // Closed: an end of stream, or a reset for the bytes the receiver had no reason to read.
        val closed = try {
            client.getInputStream().read() == -1
        } catch (_: java.net.SocketException) {
            true
        }
        assertTrue(closed)
    }
}
