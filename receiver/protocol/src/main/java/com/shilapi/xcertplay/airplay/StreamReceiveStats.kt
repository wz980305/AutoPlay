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
    /** The frames of this window and how far apart the iPhone made them, by its own times (review 2027-01-02): steps of
     *  up to 21 ms (60 a second), up to 42 (30), up to 58 (20) and longer ones. The page asks for 60 frames a second and
     *  about 36 arrived on every drive since November 2026, whatever the version; the counts were all there was to go
     *  by. These say whether the iPhone makes 30 with some in between, or 60 of which it leaves some out. */
    private var frames = 0
    private val paces = IntArray(4)
    /** Freezes as the page counts them (a gap of over 250 ms with frames flowing before and after it), seen where the
     *  stream enters the box, and for each whether the iPhone's own times have the gap ("src": it made no frame) or
     *  not ("up": the frame was made in time and came late, the iPhone's Wi-Fi to the box). The window's two maxima
     *  above cannot tell one freeze from a still screen in the same five seconds; this can (review 2026-12-15). */
    private var lastFrameAtNs = 0L
    private var gapsNs = longArrayOf(Long.MAX_VALUE, Long.MAX_VALUE)
    private var heldStepUs = -1L
    private var stalls = 0
    private var sourceStalls = 0
    private var uplinkStalls = 0
    private var sourceMaxMs = 0L
    private var uplinkMaxMs = 0L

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

    /** One video frame, just received ([received] was called for it): its time in the sender's clock ([ntp], 32.32
     *  fixed point; 0 or a step back is ignored). True when the frame ends a pause the iPhone made itself (1.8.2): the
     *  gap before it was over [PAUSE_NS] and its own time stepped by at least half of it, the rule the freeze split
     *  below uses. The page is told (Wire.FLAG_AFTER_PAUSE) and does not count such a gap as a freeze: the drives of
     *  2026-12-20 showed 251 of the box's 265 "freezes" to be the iPhone sending nothing new, on a still screen or one
     *  that changes once a second (srcMaxMs mostly 0.7-1 s, 15 over 5 s, up to 24 s). */
    fun frameTime(ntp: Long): Boolean {
        val last = lastFrameTime
        var stepUs = -1L
        if (ntp != 0L && last != 0L && java.lang.Long.compareUnsigned(ntp, last) > 0) {
            val step = ntpToMicros(ntp - last)
            if (step < 60_000_000L) {
                stepUs = step
                maxFrameStepUs = maxOf(maxFrameStepUs, step)
                paces[if (step <= 21_000) 0 else if (step <= 42_000) 1 else if (step <= 58_000) 2 else 3]++
            }
        }
        frames++
        if (ntp != 0L) lastFrameTime = ntp
        // The freeze rule of the page (video.ts pushFrame), on the times the frames reached the box.
        val gapNs = if (lastFrameAtNs != 0L) processingStart - lastFrameAtNs else Long.MAX_VALUE
        lastFrameAtNs = processingStart
        val (beforeNs, heldNs) = gapsNs
        if (beforeNs < FLOWING_NS && heldNs > FREEZE_NS && heldNs != Long.MAX_VALUE && gapNs < FLOWING_NS) {
            stalls++
            val heldMs = heldNs / 1_000_000
            if (heldStepUs >= 0) {
                // The iPhone's times have at least half of it: it made no frame. Otherwise the frame came late.
                if (heldStepUs * 1000 >= heldNs / 2) { sourceStalls++; sourceMaxMs = maxOf(sourceMaxMs, heldMs) }
                else { uplinkStalls++; uplinkMaxMs = maxOf(uplinkMaxMs, (heldNs - heldStepUs * 1000 + 500_000) / 1_000_000) }
            }
        }
        gapsNs = longArrayOf(heldNs, gapNs)
        heldStepUs = stepUs
        return gapNs != Long.MAX_VALUE && gapNs > PAUSE_NS && stepUs >= 0 && stepUs * 1000 >= gapNs / 2
    }

    fun processed() {
        maxProcessNs = maxOf(maxProcessNs, nowNs() - processingStart)
        flush()
    }

    fun flush(ended: Boolean = false) {
        val now = nowNs()
        if (!ended && now - windowStart < 5_000_000_000L) return
        val pace = if (frames > 0) " frames=$frames at60=${paces[0]} at30=${paces[1]} at20=${paces[2]} slower=${paces[3]}" else ""
        val frameStep = (if (maxFrameStepUs >= 0) " ptsMaxMs=${(maxFrameStepUs + 500) / 1000}" else "") +
            (if (stalls > 0) " stalls=$stalls srcStalls=$sourceStalls upStalls=$uplinkStalls srcMaxMs=$sourceMaxMs upMaxMs=$uplinkMaxMs" else "")
        // Numbered packets (audio over UDP) can be missing or late; the screen's frames come over TCP and have no
        // numbers, so its line leaves the two counts out and stays within what the box's record keeps of a line.
        val order = if (nextSequence != null) " seqForwardGaps=$forwardGapPackets lateOrDuplicate=$lateOrDuplicate" else ""
        runCatching { report("Receive: $label packets=$packets bytes=$bytes readMaxMs=${maxReadNs / 1_000_000} " +
            "processMaxUs=${maxProcessNs / 1000}$order$pace ended=$ended$frameStep") }
        windowStart = now
        packets = 0
        bytes = 0
        maxReadNs = 0
        maxProcessNs = 0
        forwardGapPackets = 0
        lateOrDuplicate = 0
        maxFrameStepUs = -1L
        frames = 0
        paces.fill(0)
        stalls = 0; sourceStalls = 0; uplinkStalls = 0; sourceMaxMs = 0; uplinkMaxMs = 0
    }

    private companion object {
        const val FLOWING_NS = 60_000_000L
        const val FREEZE_NS = 250_000_000L
        /** Half of a freeze: a frame after a shorter gap is never the end of one, whatever the page adds to it. */
        const val PAUSE_NS = FREEZE_NS / 2
        /** A 32.32 fixed-point interval (seconds, fraction) in µs. */
        fun ntpToMicros(value: Long): Long = (value ushr 32) * 1_000_000L + ((value and 0xffffffffL) * 1_000_000L ushr 32)
    }
}
