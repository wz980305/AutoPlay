package com.shilapi.xcertplay.airplay

/** Receive-thread timing only: no payloads, endpoint addresses, or route data. */
internal class StreamReceiveStats(
    private val label: String,
    private val report: (String) -> Unit,
    private val nowNs: () -> Long = System::nanoTime,
) {
    private var windowStart = nowNs()
    private var readStart = windowStart
    private var processingStart = windowStart
    private var packets = 0
    private var bytes = 0L
    private var maxReadNs = 0L
    private var maxProcessNs = 0L
    private var nextSequence: Int? = null
    private var forwardGapPackets = 0
    private var lateOrDuplicate = 0
    /** The sender's own clock on each frame (the screen header's NTP time, 32.32 fixed point), and the largest step
     *  between two frames in this window: a gap in the stream that the iPhone also has in its own times is a frame it
     *  did not make (still screen, a pause); one it does not have is a frame that came late (2026-12-15). */
    private var lastFrameTime = 0L
    private var maxFrameStepUs = -1L

    fun reading() { readStart = nowNs() }

    fun received(size: Int, sequence: Int? = null) {
        processingStart = nowNs()
        maxReadNs = maxOf(maxReadNs, processingStart - readStart)
        packets++
        bytes += size
        if (sequence != null) {
            val expected = nextSequence
            val delta = if (expected == null) 0 else (sequence - expected) and 0xffff
            if (delta < 0x8000) {
                forwardGapPackets += delta
                nextSequence = (sequence + 1) and 0xffff
            } else lateOrDuplicate++
        }
    }

    /** One video frame's time in the sender's clock ([ntp], 32.32 fixed point; 0 or a step back is ignored). */
    fun frameTime(ntp: Long) {
        val last = lastFrameTime
        if (ntp != 0L && last != 0L && java.lang.Long.compareUnsigned(ntp, last) > 0) {
            val step = ntpToMicros(ntp - last)
            if (step < 60_000_000L) maxFrameStepUs = maxOf(maxFrameStepUs, step)
        }
        if (ntp != 0L) lastFrameTime = ntp
    }

    fun processed() {
        maxProcessNs = maxOf(maxProcessNs, nowNs() - processingStart)
        flush()
    }

    fun flush(ended: Boolean = false) {
        val now = nowNs()
        if (!ended && now - windowStart < 5_000_000_000L) return
        val frameStep = if (maxFrameStepUs >= 0) " ptsMaxMs=${(maxFrameStepUs + 500) / 1000}" else ""
        runCatching { report("Receive: $label packets=$packets bytes=$bytes readMaxMs=${maxReadNs / 1_000_000} " +
            "processMaxUs=${maxProcessNs / 1000} seqForwardGaps=$forwardGapPackets " +
            "lateOrDuplicate=$lateOrDuplicate ended=$ended$frameStep") }
        windowStart = now
        packets = 0
        bytes = 0
        maxReadNs = 0
        maxProcessNs = 0
        forwardGapPackets = 0
        lateOrDuplicate = 0
        maxFrameStepUs = -1L
    }

    private companion object {
        /** A 32.32 fixed-point interval (seconds, fraction) in µs. */
        fun ntpToMicros(value: Long): Long = (value ushr 32) * 1_000_000L + ((value and 0xffffffffL) * 1_000_000L ushr 32)
    }
}
