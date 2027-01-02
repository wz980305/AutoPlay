package com.shilapi.xcertplay.airplay

import org.junit.Assert.*
import org.junit.Test

class StreamReceiveStatsTest {
    @Test fun separatesSocketWaitFromLocalProcessingAndTracksSequenceWrap() {
        var clock = 0L
        val output = mutableListOf<String>()
        val stats = StreamReceiveStats("audio", output::add) { clock }
        fun packet(sequence: Int) {
            stats.reading()
            clock += 400_000_000L
            stats.received(100, sequence)
            clock += 200_000L
            stats.processed()
        }
        packet(65535)
        packet(0)
        packet(3) // two missing, then one late packet arrives
        packet(2)
        packet(4)
        stats.flush(ended = true)
        assertEquals(1, output.size)
        assertTrue(output.single().contains("readMaxMs=400 processMaxUs=200 seqForwardGaps=2 lateOrDuplicate=1"))
        assertTrue(output.single().contains("packets=5 bytes=500"))
    }

    @Test fun reportResetsWindowButRetainsSequenceContinuity() {
        var clock = 0L
        val output = mutableListOf<String>()
        val stats = StreamReceiveStats("audio", output::add) { clock }
        stats.reading()
        clock = 5_000_000_000L
        stats.received(10, 1)
        stats.processed()
        stats.reading()
        stats.received(20, 3)
        stats.processed()
        stats.flush(true)
        assertEquals(2, output.size)
        assertTrue(output.last().contains("packets=1 bytes=20 readMaxMs=0"))
        assertTrue(output.last().contains("seqForwardGaps=1"))
    }

    @Test fun reportsTheSendersLargestFrameStep() {
        val output = mutableListOf<String>()
        val stats = StreamReceiveStats("video", output::add) { 0L }
        fun ntp(seconds: Long, millis: Long) = (seconds shl 32) or (millis * (1L shl 32) / 1000)
        stats.frameTime(ntp(100, 0))
        stats.frameTime(ntp(100, 25))
        stats.frameTime(ntp(100, 205))    // the iPhone made no frame for 180 ms
        stats.frameTime(ntp(100, 100))    // a step back is ignored
        stats.frameTime(0L)               // and so is no time at all
        stats.frameTime(ntp(100, 230))
        stats.flush(ended = true)
        assertTrue(output.single(), output.single().endsWith("ended=true ptsMaxMs=180"))

        assertFalse("no freeze, no freeze figures", output.single().contains("stalls="))
        assertFalse("frames have no numbers to be missing or late by", output.single().contains("seqForwardGaps"))

        val none = mutableListOf<String>()
        StreamReceiveStats("video", none::add) { 0L }.apply { frameTime(0L); flush(ended = true) }
        assertFalse("no times, no figure", none.single().contains("ptsMaxMs"))
    }

    @Test fun howFarApartTheIphoneMakesItsFrames() {
        // The page asks for 60 a second; about 36 arrived on every recorded drive (review 2027-01-02).
        val output = mutableListOf<String>()
        var clock = 0L
        val stats = StreamReceiveStats("video", output::add) { clock }
        var sender = 0L
        fun ntp(micros: Long) = ((100L + micros / 1_000_000) shl 32) or ((micros % 1_000_000) * (1L shl 32) / 1_000_000)
        fun frame(stepMicros: Long) { sender += stepMicros; stats.received(1000); stats.frameTime(ntp(sender)); stats.processed() }
        frame(0)                                   // the first has no step
        repeat(3) { frame(16_667) }                // 60 a second
        repeat(5) { frame(33_333) }                // 30
        frame(50_000)                              // 20
        // Each still within its own, just under its limit: a time in the stream's 32.32 fixed point is a µs off at most.
        frame(20_990); frame(41_990); frame(57_990)
        frame(58_010); frame(1_000_000)            // slower
        stats.flush(ended = true)
        assertTrue(output.single(), output.single().contains(" frames=15 at60=4 at30=6 at20=2 slower=2 ended=true"))
        // A new window counts anew, and a stream without frames (audio) says nothing of them.
        frame(33_333); clock = 6_000_000_000L; frame(33_333)
        assertTrue(output.last(), output.last().contains(" frames=2 at60=0 at30=2 at20=0 slower=0 ended=false"))
        val audio = mutableListOf<String>()
        StreamReceiveStats("audio", audio::add) { 0L }.apply { received(10, 1); flush(ended = true) }
        assertFalse(audio.single(), audio.single().contains("frames="))
    }

    @Test fun aFreezeIsTheIphonesOrItsWifis() {
        // Frames every 25 ms. One gap of 300 ms that the iPhone's own times have too (it made no frame), and one of
        // 320 ms that they do not have (the frame was made 25 ms after the one before and came late).
        var clock = 1_000_000_000L
        val output = mutableListOf<String>()
        val stats = StreamReceiveStats("video", output::add) { clock }
        var sender = 0L
        fun ntp(millis: Long) = ((100L + millis / 1000) shl 32) or ((millis % 1000) * (1L shl 32) / 1000)
        fun frame(afterMs: Long, senderStepMs: Long = afterMs) {
            stats.reading(); clock += afterMs * 1_000_000; sender += senderStepMs
            stats.received(1000); stats.frameTime(ntp(sender)); stats.processed()
        }
        repeat(4) { frame(25) }
        frame(300)                       // the iPhone paused
        repeat(4) { frame(25) }
        frame(320, senderStepMs = 25)    // made in time, late on the way
        repeat(4) { frame(25) }
        frame(1000)                      // a still screen: one frame a second is no freeze
        frame(1000)
        stats.flush(ended = true)
        val line = output.single()
        assertTrue(line, line.endsWith("ptsMaxMs=1000 stalls=2 srcStalls=1 upStalls=1 srcMaxMs=300 upMaxMs=295"))
        assertTrue("short enough for the box's diagnostic record (300 characters a line)", line.length < 300)

        // Without the sender's times a freeze is counted, on neither side.
        val plain = mutableListOf<String>()
        clock = 1_000_000_000L
        val untimed = StreamReceiveStats("video", plain::add) { clock }
        for (ms in listOf(25L, 25L, 25L, 400L, 25L, 25L)) { untimed.reading(); clock += ms * 1_000_000; untimed.received(1000); untimed.frameTime(0L); untimed.processed() }
        untimed.flush(ended = true)
        assertTrue(plain.single(), plain.single().endsWith("ended=true stalls=1 srcStalls=0 upStalls=0 srcMaxMs=0 upMaxMs=0"))
    }

    @Test fun aFrameThatEndsAPauseOfTheIphonesOwnIsMarked() {
        // 1.8.2: the page is told, and does not count the gap as a freeze. The drives of 2026-12-20: 251 of the box's
        // 265 freezes were the iPhone sending nothing new (a still screen, or one that changes once a second).
        var clock = 1_000_000_000L
        val stats = StreamReceiveStats("video", {}) { clock }
        var sender = 0L
        fun ntp(millis: Long) = ((100L + millis / 1000) shl 32) or ((millis % 1000) * (1L shl 32) / 1000)
        fun frame(afterMs: Long, senderStepMs: Long = afterMs, timed: Boolean = true): Boolean {
            stats.reading(); clock += afterMs * 1_000_000; sender += senderStepMs
            stats.received(1000)
            return stats.frameTime(if (timed) ntp(sender) else 0L).also { stats.processed() }
        }
        assertFalse("the first frame ends no gap", frame(0))
        assertFalse(frame(25))
        assertTrue("a still screen: the iPhone's own time has the gap", frame(950))
        assertFalse("made in time and late on the way: a freeze, not a pause", frame(400, senderStepMs = 25))
        assertTrue("most of the gap is the iPhone's", frame(300, senderStepMs = 160))
        assertFalse("less than half of it is", frame(300, senderStepMs = 140))
        assertTrue("half a freeze is enough to be told", frame(130))
        assertFalse("a shorter gap is never the end of a freeze", frame(120))
        assertFalse("without the iPhone's times nothing is said", frame(900, timed = false))
    }
}
