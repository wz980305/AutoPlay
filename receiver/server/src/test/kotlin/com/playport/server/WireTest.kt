package com.playport.server

import com.shilapi.xcertplay.airplay.VideoCodec
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class WireTest {
    @Test fun videoConfigPreservesTheExactCodecDescription() {
        val description = byteArrayOf(1, 100, 0, 31, 0xff.toByte())
        val frame = Wire.videoConfig(110, VideoCodec.H264, 1920, 1080, description)
        assertEquals(11 + description.size, frame.size)
        assertArrayEquals(description, frame.copyOfRange(11, frame.size))
    }

    @Test
    fun audioSpecificConfigMatchesAacLcProfiles() {
        assertArrayEquals(byteArrayOf(0x12, 0x10), Wire.audioSpecificConfig(44_100, 2))
        assertArrayEquals(byteArrayOf(0x11, 0x90.toByte()), Wire.audioSpecificConfig(48_000, 2))
        assertArrayEquals(byteArrayOf(0x11, 0x88.toByte()), Wire.audioSpecificConfig(48_000, 1))
    }

    @Test
    fun keyframeDetectionFindsH264Idr() {
        val idr = byteArrayOf(0, 0, 0, 1, 0x65, 0x11, 0x22)
        val delta = byteArrayOf(0, 0, 0, 1, 0x41, 0x11, 0x22)
        assertTrue(Wire.isKeyFrame(idr, VideoCodec.H264))
        assertFalse(Wire.isKeyFrame(delta, VideoCodec.H264))
    }

    @Test
    fun keyframeDetectionFindsH265Irap() {
        // H.265 NAL header: (type << 1); type 19 = IDR_W_RADL.
        val idr = byteArrayOf(0, 0, 0, 1, (19 shl 1).toByte(), 0x01)
        val delta = byteArrayOf(0, 0, 0, 1, (1 shl 1).toByte(), 0x01)
        assertTrue(Wire.isKeyFrame(idr, VideoCodec.H265))
        assertFalse(Wire.isKeyFrame(delta, VideoCodec.H265))
    }

    @Test
    fun byteSwapConvertsBigEndianSamples() {
        val payload = byteArrayOf(0x12, 0x34, 0xAB.toByte(), 0xCD.toByte())
        assertArrayEquals(
            byteArrayOf(0x34, 0x12, 0xCD.toByte(), 0xAB.toByte()),
            Wire.byteSwapS16(payload),
        )
    }

    @Test
    fun videoFrameHeaderCarriesFlagsAndPayload() {
        val payload = byteArrayOf(1, 2, 3)
        val frame = Wire.videoFrame(0, keyframe = true, naluBytes = payload)
        assertEquals(Wire.VIDEO_FRAME, frame[0])
        assertEquals(0.toByte(), frame[1])
        assertEquals(Wire.FLAG_KEYFRAME, frame[2])
        assertEquals(3, frame.size - 11)
        assertArrayEquals(payload, frame.copyOfRange(11, frame.size))
        assertEquals("no send time given: 0, as before 2026-12-15", 0L,
            java.nio.ByteBuffer.wrap(frame, 3, 8).order(java.nio.ByteOrder.LITTLE_ENDIAN).long)
    }

    @Test
    fun videoFrameCarriesTheBoxsSendTime() {
        val frame = Wire.videoFrame(0, keyframe = false, naluBytes = byteArrayOf(9), sentUs = 123_456_789_012L)
        assertEquals(123_456_789_012L, java.nio.ByteBuffer.wrap(frame, 3, 8).order(java.nio.ByteOrder.LITTLE_ENDIAN).long)
        assertEquals(9.toByte(), frame[11])
        val held = Wire.withFlag(frame, Wire.FLAG_AFTER_HOLD)
        assertEquals("held back, not a keyframe", 2.toByte(), held[2])
        assertEquals("the frame every other page gets is unchanged", 0.toByte(), frame[2])
        assertEquals(3.toByte(), Wire.withFlag(Wire.videoFrame(0, true, byteArrayOf(1)), Wire.FLAG_AFTER_HOLD)[2])
    }

    @Test
    fun videoFrameSaysWhenTheIphoneItselfPausedBeforeIt() {
        // 1.8.2: the page does not count the gap before such a frame as a freeze (video.ts).
        assertEquals(4.toByte(), Wire.videoFrame(0, keyframe = false, naluBytes = byteArrayOf(9), afterPause = true)[2])
        assertEquals(5.toByte(), Wire.videoFrame(0, keyframe = true, naluBytes = byteArrayOf(9), afterPause = true)[2])
        assertEquals("held back as well", 6.toByte(),
            Wire.withFlag(Wire.videoFrame(0, false, byteArrayOf(9), afterPause = true), Wire.FLAG_AFTER_HOLD)[2])
        assertEquals("not asked: as before", 0.toByte(), Wire.videoFrame(0, false, byteArrayOf(9))[2])
    }
}
