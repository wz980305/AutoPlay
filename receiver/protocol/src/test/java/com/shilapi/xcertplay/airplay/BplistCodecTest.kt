package com.shilapi.xcertplay.airplay

import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Test
import java.io.ByteArrayOutputStream
import kotlin.random.Random

/** Binary plists both ways, and what a peer's plist may no longer make the decoder do (review 2026-12-04). */
class BplistCodecTest {
    private fun be(value: Long, size: Int) = ByteArray(size) { (value ushr (8 * (size - 1 - it))).toByte() }

    /** A plist of the given objects, each one's bytes as written, with a trailer that can be made to lie. */
    private fun bplist(
        objects: List<ByteArray>,
        top: Long = 0,
        refSize: Int = 1,
        offsetSize: Int = 1,
        numObjects: Long = objects.size.toLong(),
        offsetTable: Long? = null,
        offsets: List<Long>? = null,
    ): ByteArray {
        val out = ByteArrayOutputStream()
        out.write("bplist00".toByteArray(Charsets.US_ASCII))
        val written = ArrayList<Long>()
        for (item in objects) {
            written.add(out.size().toLong())
            out.write(item)
        }
        val table = out.size().toLong()
        for (offset in offsets ?: written) out.write(be(offset, offsetSize))
        val trailer = ByteArray(32)
        trailer[6] = offsetSize.toByte()
        trailer[7] = refSize.toByte()
        be(numObjects, 8).copyInto(trailer, 8)
        be(top, 8).copyInto(trailer, 16)
        be(offsetTable ?: table, 8).copyInto(trailer, 24)
        out.write(trailer)
        return out.toByteArray()
    }

    private fun refused(bytes: ByteArray, why: String) {
        try {
            BplistCodec.decode(bytes)
            fail("decoded: $why")
        } catch (_: IllegalArgumentException) {
        }
    }

    private val setup: Map<String, Any?> = linkedMapOf(
        "deviceID" to "AA:BB:CC:DD:EE:FF",
        "sessionUUID" to "3F2504E0-4F89-11D3-9A0C-0305E82C3301",
        "name" to "iPhone · 测试用的名字",
        "timingPort" to 7010L,
        "streams" to listOf(
            linkedMapOf("type" to 110L, "latencyMs" to 75L),
            linkedMapOf("type" to 100L, "audioType" to "default", "rate" to 1.5),
        ),
        "isMedia" to true,
        "lowLatency" to false,
        "big" to 70_000L,
    )

    @Test
    fun whatTheEncoderWritesComesBackTheSame() {
        assertEquals(setup, BplistCodec.decode(BplistCodec.encode(setup)))
        val data = ByteArray(300) { it.toByte() }
        val decoded = BplistCodec.decode(BplistCodec.encode(linkedMapOf("data" to data))) as Map<*, *>
        assertArrayEquals(data, decoded["data"] as ByteArray)
        val long = "x".repeat(70_000)   // a count of four bytes after the marker
        assertEquals(listOf(long, "short"), BplistCodec.decode(BplistCodec.encode(listOf(long, "short"))))
    }

    @Test
    fun aCountPastTheEndIsRefused() {
        // An array of 2^31 - 1 references: before, it allocated them before reading the first.
        refused(bplist(listOf(byteArrayOf(0xaf.toByte(), 0x12) + be(0x7fff_ffff, 4))), "array count")
        refused(bplist(listOf(byteArrayOf(0xdf.toByte(), 0x12) + be(0x7fff_ffff, 4))), "dict count")
        refused(bplist(listOf(byteArrayOf(0x5f, 0x10, 0x40) + "short".toByteArray())), "string count")
        refused(bplist(listOf(byteArrayOf(0x6f, 0x13) + be(Long.MAX_VALUE, 8))), "utf-16 count")
        refused(bplist(listOf(byteArrayOf(0x4f, 0x14) + ByteArray(16))), "a count's int of 16 bytes")
        refused(bplist(listOf(byteArrayOf(0x14) + ByteArray(4))), "an int of 16 bytes")
    }

    @Test
    fun aListThatHoldsItselfIsRefused() {
        refused(bplist(listOf(byteArrayOf(0xa1.toByte(), 0x00))), "self-reference")
        // Two dictionaries holding each other.
        refused(
            bplist(listOf(byteArrayOf(0xd1.toByte(), 0x02, 0x01), byteArrayOf(0xd1.toByte(), 0x02, 0x00), byteArrayOf(0x51, 0x6b))),
            "mutual reference",
        )
    }

    @Test
    fun objectsSharedIntoMillionsAreRefused() {
        // 24 lists each holding the next one twice unfold into 2^24 objects.
        val objects = (0 until 24).map { byteArrayOf(0xa2.toByte(), (it + 1).toByte(), (it + 1).toByte()) } + listOf(byteArrayOf(0x09))
        refused(bplist(objects), "shared objects")
        // Sharing in moderation is fine.
        val few = (0 until 8).map { byteArrayOf(0xa2.toByte(), (it + 1).toByte(), (it + 1).toByte()) } + listOf(byteArrayOf(0x09))
        assertTrue(BplistCodec.decode(bplist(few)) is List<*>)
    }

    @Test
    fun aTrailerThatLiesIsRefused() {
        val one = listOf(byteArrayOf(0x09))
        assertEquals(true, BplistCodec.decode(bplist(one)))
        refused(bplist(one, offsetSize = 0), "offset size 0")
        refused(bplist(one, refSize = 9), "reference size 9")
        refused(bplist(one, numObjects = 0x7fff_ffff), "2^31 - 1 objects")
        refused(bplist(one, numObjects = Long.MAX_VALUE), "2^63 - 1 objects")
        refused(bplist(one, numObjects = 0), "no objects")
        refused(bplist(one, top = 1), "top past the objects")
        refused(bplist(one, top = -1), "negative top")
        refused(bplist(one, offsetTable = 4), "table in the header")
        refused(bplist(one, offsetTable = 1L shl 40), "table past the end")
        refused(bplist(one, offsets = listOf(200)), "object past the table")
        refused(bplist(one, offsets = listOf(2)), "object in the header")
    }

    @Test
    fun aReferencePastTheObjectsIsRefused() {
        refused(bplist(listOf(byteArrayOf(0xa1.toByte(), 0x05))), "reference 5 of 1")
        refused(bplist(listOf(byteArrayOf(0xa1.toByte()) + be(-1, 8)), refSize = 8), "negative reference")
    }

    @Test
    fun aDamagedPlistOnlyEverFailsAsAnArgument() {
        val good = BplistCodec.encode(setup)
        val random = Random(20261204)
        repeat(20_000) { round ->
            val bytes = if (round % 10 == 9) good.copyOf(random.nextInt(good.size)) else good.copyOf()
            repeat(1 + random.nextInt(3)) {
                if (bytes.isNotEmpty()) bytes[random.nextInt(bytes.size)] = random.nextInt(256).toByte()
            }
            try {
                BplistCodec.decode(bytes)
            } catch (_: IllegalArgumentException) {
            } catch (other: Throwable) {
                fail("round $round: ${other.javaClass.name}: ${other.message}")
            }
        }
    }
}
