package com.playport.server

import io.ktor.websocket.Frame
import kotlinx.coroutines.channels.Channel
import org.junit.Assert.*
import org.junit.Test

class ViewerBackpressureTest {
    @Test fun droppedDeltaRequiresANewKeyframe() {
        val queue = Channel<Frame>(1)
        val client = WsClient(queue)
        assertTrue(client.offerVideo(Frame.Binary(true, byteArrayOf(1)), true))
        assertTrue(client.imageReady.get())
        assertFalse(client.offerVideo(Frame.Binary(true, byteArrayOf(2)), false))
        assertFalse("a decoder missing a reference frame must not receive later deltas", client.imageReady.get())
        queue.tryReceive()
        assertTrue(client.offerVideo(Frame.Binary(true, byteArrayOf(3)), true))
        assertTrue(client.imageReady.get())
        queue.close()
    }

    @Test fun droppedKeyframeDoesNotUnlockDeltas() {
        val queue = Channel<Frame>(1)
        val client = WsClient(queue)
        client.offer(Frame.Text("control"))
        assertFalse(client.offerVideo(Frame.Binary(true, byteArrayOf(1)), true))
        assertFalse(client.imageReady.get())
        queue.close()
    }
}

/** Where a frozen picture came from (2026-12-15): the page sets the box's send times against its own, and a frame the
 *  box sends after holding some back says so, so that freeze counts on the box-to-car side. */
class HeldBackFlagTest {
    @Test fun aFrameAfterFramesHeldBackSaysSo() {
        val dir = java.nio.file.Files.createTempDirectory("held")
        val scope = kotlinx.coroutines.CoroutineScope(kotlinx.coroutines.Dispatchers.Unconfined)
        val hub = WebHub(ServerConfig(identityDir = dir, stateDir = dir), DisplayState(640, 480, 30, 100), scope)
        val queue = Channel<Frame>(1)
        val client = WsClient(queue)
        @Suppress("UNCHECKED_CAST")
        (WebHub::class.java.getDeclaredField("clients").apply { isAccessible = true }.get(hub) as MutableSet<WsClient>).add(client)
        fun flags() = (queue.tryReceive().getOrNull() as Frame.Binary).data[2].toInt()
        fun sentUs(frame: Frame) = java.nio.ByteBuffer.wrap(frame.data, 3, 8).order(java.nio.ByteOrder.LITTLE_ENDIAN).long

        hub.broadcastVideoFrame(0, true, byteArrayOf(1))
        val first = queue.tryReceive().getOrNull()!!
        assertEquals("a keyframe, nothing held back", 1, first.data[2].toInt())
        assertTrue("stamped with the box's clock", sentUs(first) > 0)
        hub.broadcastVideoFrame(0, false, byteArrayOf(2))
        hub.broadcastVideoFrame(0, false, byteArrayOf(3))   // the queue is full: held back
        assertEquals(0, flags())
        hub.broadcastVideoFrame(0, false, byteArrayOf(4))   // a delta after a drop waits for a keyframe
        assertNull(queue.tryReceive().getOrNull())
        hub.broadcastVideoFrame(0, true, byteArrayOf(5))
        assertEquals("the keyframe after them says frames were held back", 1 or Wire.FLAG_AFTER_HOLD.toInt(), flags())
        hub.broadcastVideoFrame(0, false, byteArrayOf(6))
        assertEquals("and the next one no longer", 0, flags())
        // 1.8.2: a frame after the iPhone's own pause says so to every page, and through the bridge from the stream.
        hub.broadcastVideoFrame(0, false, byteArrayOf(7), afterPause = true)
        assertEquals(Wire.FLAG_AFTER_PAUSE.toInt(), flags())
        WebBridge(hub).onVideoFrame(0, byteArrayOf(0, 0, 0, 1, 0x41, 8), afterPause = true)
        assertEquals("the bridge passes it on", Wire.FLAG_AFTER_PAUSE.toInt(), flags())
        WebBridge(hub).onVideoFrame(0, byteArrayOf(0, 0, 0, 1, 0x41, 9))
        assertEquals("a frame from elsewhere: no pause", 0, flags())
        queue.close()
    }
}
