package com.shilapi.xcertplay.transport

import com.shilapi.xcertplay.iap2.session.Iap2Session
import com.shilapi.xcertplay.iap2.wire.Iap2Frame
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.util.concurrent.LinkedBlockingQueue
import java.util.concurrent.TimeUnit

/**
 * What the box has to say goes out at once (review 2026-12-22). The link's one worker reads and writes; it used to
 * notice a queued message when its read timed out, 100 ms later, and connecting an iPhone is ten answers in a row.
 */
class Iap2LinkWakeTest {
    /** A stream whose read ends for data or for a wake, never by its timeout: a message that waited for that stays unsent. */
    private class Patient : BlockingDuplexByteStream {
        private val inbound = LinkedBlockingQueue<ByteArray>()
        val sent = LinkedBlockingQueue<ByteArray>()
        fun offer(bytes: ByteArray) = inbound.put(bytes)
        override fun send(data: ByteArray) = sent.put(data)
        override fun recv(maxBytes: Int, timeoutMillis: Long): ByteArray? =
            (inbound.poll(20, TimeUnit.SECONDS) ?: return null).takeUnless { it === WAKE }
        override fun wake() = inbound.put(WAKE)
        override fun close() = inbound.put(ByteArray(0))
        private companion object { val WAKE = ByteArray(0) }
    }

    /** The peer's own link engine, fed by hand. */
    private fun negotiate(stream: Patient): Iap2LinkEngine {
        val peer = Iap2LinkEngine()
        peer.start(wiredInitiator = false, nowMillis = 0)
        repeat(20) {
            peer.takeOutput().takeIf { it.isNotEmpty() }?.let(stream::offer)
            stream.sent.poll(200, TimeUnit.MILLISECONDS)?.let { peer.feed(it, 0) }
            if (peer.state() == Iap2LinkEngine.State.NORMAL) {
                peer.takeOutput().takeIf { it.isNotEmpty() }?.let(stream::offer)
                while (peer.pollEvent() != null) { /* writable */ }
                return peer
            }
        }
        error("the link did not come up")
    }

    @Test fun aQueuedMessageDoesNotWaitForTheReadToTimeOut() {
        val stream = Patient()
        Iap2Session.openWireless(stream).use { session ->
            val peer = negotiate(stream)
            assertTrue(session.awaitReady(5_000))
            repeat(3) { index ->
                session.send(Iap2Frame(0x5702 + index, ByteArray(4)))
                var heard: Iap2LinkEngine.Event? = null
                val deadline = System.nanoTime() + 5_000_000_000
                while (heard == null && System.nanoTime() < deadline) {
                    stream.sent.poll(100, TimeUnit.MILLISECONDS)?.let { peer.feed(it, 0) }
                    heard = generateSequence { peer.pollEvent() }.firstOrNull { it is Iap2LinkEngine.Event.Control }
                }
                assertNotNull("message $index is still waiting", heard)
                assertEquals(10, (heard as Iap2LinkEngine.Event.Control).bytes.size)
                stream.offer(ack(peer))
            }
        }
    }

    /** The peer acknowledges when its own timer is due, as on a link where it has nothing else to say. */
    private fun ack(peer: Iap2LinkEngine): ByteArray = peer.run { advanceTime(10_000); takeOutput() }

    /** Frames are written out for a log only when there is one. */
    @Test fun framesAreWrittenOutOnlyForAReader() {
        val stream = Patient()
        val lines = LinkedBlockingQueue<String>()
        Iap2Session.openWireless(stream, "test", lines::put).use { session ->
            negotiate(stream)
            assertTrue(session.awaitReady(5_000))
            session.send(Iap2Frame(0x5702, ByteArray(0)))
        }
        val said = lines.toList()
        assertTrue(said.toString(), said.any { "TX [test] 0x5702" in it })
        assertTrue(said.toString(), said.any { "IAP2 CLOSE [test]" in it })
    }
}
