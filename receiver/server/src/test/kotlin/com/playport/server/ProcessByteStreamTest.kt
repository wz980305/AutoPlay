package com.playport.server

import java.io.ByteArrayInputStream
import java.io.ByteArrayOutputStream
import java.io.InputStream
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import org.junit.Assert.*
import org.junit.Test

class ProcessByteStreamTest {
    private class Child : Process() {
        val drained = CountDownLatch(1)
        private val chunks = ArrayDeque(listOf("abcd".toByteArray(), "EFGH".toByteArray()))
        private val input = object : InputStream() {
            override fun read(): Int = error("bulk reads only")
            override fun read(buffer: ByteArray, offset: Int, length: Int): Int {
                if (chunks.isEmpty()) { drained.countDown(); return -1 }
                val next = chunks.removeFirst()
                next.copyInto(buffer, offset)
                return next.size
            }
        }
        override fun getInputStream() = input
        override fun getErrorStream() = ByteArrayInputStream(byteArrayOf())
        override fun getOutputStream() = ByteArrayOutputStream()
        override fun waitFor() = 0
        override fun exitValue() = 0
        override fun destroy() {}
    }

    @Test fun partialReadsPreserveOrderAheadOfAlreadyQueuedChunks() {
        val child = Child()
        ProcessByteStream(child, "test").use { stream ->
            assertTrue(child.drained.await(2, TimeUnit.SECONDS))
            for (expected in listOf("ab", "cd", "EF", "GH")) {
                assertArrayEquals(expected.toByteArray(), stream.recv(2, 1000))
            }
            assertArrayEquals(byteArrayOf(), stream.recv(2, 1000))
            assertArrayEquals(byteArrayOf(), stream.recv(2, 0))
        }
    }

    /** A child that says nothing: a read waits until it is woken, which is no end of the stream. */
    @Test fun aWakeEndsTheWaitAndNothingElse() {
        val silent = java.io.PipedInputStream(java.io.PipedOutputStream())
        val child = object : Process() {
            override fun getInputStream() = silent
            override fun getErrorStream() = ByteArrayInputStream("first line\n\nsecond line\n".toByteArray())
            override fun getOutputStream() = ByteArrayOutputStream()
            override fun waitFor() = 0
            override fun exitValue() = 0
            override fun destroy() {}
        }
        val lines = java.util.concurrent.LinkedBlockingQueue<String>()
        val stream = ProcessByteStream(child, "test", lines::put)
        assertEquals("first line", lines.poll(2, TimeUnit.SECONDS))
        assertEquals("second line", lines.poll(2, TimeUnit.SECONDS))
        val waited = CountDownLatch(1)
        var answer: ByteArray? = byteArrayOf(9)
        val reader = Thread { waited.countDown(); answer = stream.recv(8, 20_000) }.apply { start() }
        waited.await(2, TimeUnit.SECONDS)
        Thread.sleep(50)
        // Many wakes are one: the reads after it wait for their own time again.
        repeat(5) { stream.wake() }
        reader.join(2_000)
        assertFalse("the read did not end", reader.isAlive)
        assertNull("a wake reads like a timeout", answer)
        // One that came while no read waited ends the next one.
        stream.recv(8, 30)
        stream.wake()
        val started = System.nanoTime()
        assertNull(stream.recv(8, 5_000))
        assertTrue((System.nanoTime() - started) / 1_000_000 < 2_000)
        val again = System.nanoTime()
        assertNull(stream.recv(8, 60))
        assertTrue("a second read ended without a second wake", (System.nanoTime() - again) / 1_000_000 >= 55)
    }
}
