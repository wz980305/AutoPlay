package com.shilapi.xcertplay.airplay

/**
 * Minimal Apple binary property list (bplist00) codec for the CarPlay control channel.
 *
 * It covers the subset the stack emits and reads: dictionaries, arrays, ASCII and UTF-16
 * strings, raw data, non-negative integers, 32/64-bit reals, and booleans. Dictionary keys are
 * serialized in insertion order, matching the reference implementation this stack targets.
 */
object BplistCodec {
    private val magic = "bplist00".toByteArray(Charsets.US_ASCII)

    /**
     * How far a peer's plist may lead the decoder (AutoPlay review 2026-12-04). A count, an offset or a reference taken
     * on trust made it allocate gigabytes, a list that held itself recursed until the stack overflowed, and a few
     * objects referenced many times over unfolded into millions. OutOfMemoryError and StackOverflowError are not
     * Exceptions: they escaped every catch around a request. CarPlay's plists hold some hundred objects a few levels
     * deep. Every failure is an IllegalArgumentException.
     */
    private const val MAX_DEPTH = 32
    private const val MAX_OBJECTS_READ = 100_000

    fun decode(bytes: ByteArray): Any? {
        require(bytes.size >= 40) { "bplist: too short" }
        require(bytes.copyOfRange(0, magic.size).contentEquals(magic)) { "bplist: bad magic" }

        val trailer = bytes.size - 32
        val offsetSize = bytes[trailer + 6].toInt() and 0xff
        val refSize = bytes[trailer + 7].toInt() and 0xff
        require(offsetSize in 1..8 && refSize in 1..8) { "bplist: bad trailer sizes" }
        val numObjects = readBigEndianLong(bytes, (trailer + 8).toLong(), 8)
        val topObject = readBigEndianLong(bytes, (trailer + 16).toLong(), 8)
        val offsetTable = readBigEndianLong(bytes, (trailer + 24).toLong(), 8)
        // The objects lie between the header and the offset table, at least one byte each; the table holds
        // offsetSize bytes for each of them and ends before the trailer.
        require(offsetTable in magic.size.toLong()..trailer.toLong()) { "bplist: bad offset table" }
        require(numObjects in 1..(offsetTable - magic.size) && numObjects * offsetSize <= trailer - offsetTable) {
            "bplist: bad object count"
        }
        require(topObject in 0 until numObjects) { "bplist: bad top object" }

        val offsets = LongArray(numObjects.toInt())
        for (index in offsets.indices) {
            offsets[index] = readBigEndianLong(bytes, offsetTable + index.toLong() * offsetSize, offsetSize)
            require(offsets[index] in magic.size.toLong() until offsetTable) { "bplist: bad object offset" }
        }
        val reader = Reader(bytes, offsets, refSize, offsetTable.toInt())
        return try {
            reader.read(topObject.toInt(), 0)
        } catch (error: IndexOutOfBoundsException) {
            throw IllegalArgumentException("bplist: truncated", error)
        }
    }

    fun encode(root: Any?): ByteArray {
        val nodes = ArrayList<Node>()

        fun add(value: Any?): Int {
            val index = nodes.size
            nodes.add(Leaf(ByteArray(0)))
            when (value) {
                is Boolean -> nodes[index] = Leaf(byteArrayOf(if (value) 0x09 else 0x08))
                is java.math.BigInteger -> {
                    require(value.signum() >= 0) { "bplist: negative integers are not supported" }
                    require(value.bitLength() <= 64) { "bplist: integer exceeds 64 bits" }
                    nodes[index] = Leaf(encodeUnsignedInt(value))
                }
                is Byte, is Short, is Int, is Long -> {
                    val number = (value as Number).toLong()
                    nodes[index] = if (number >= 0) {
                        Leaf(encodeInt(number))
                    } else {
                        Leaf(byteArrayOf(0x23) + bigEndian(number.toDouble().toRawBits(), 8))
                    }
                }
                is Float, is Double -> {
                    val number = (value as Number).toDouble()
                    nodes[index] = Leaf(byteArrayOf(0x23) + bigEndian(number.toRawBits(), 8))
                }
                is String -> nodes[index] = Leaf(encodeString(value))
                is ByteArray -> nodes[index] = Leaf(marker(0x4, value.size) + value)
                is List<*> -> {
                    val refs = value.map { add(it) }.toIntArray()
                    nodes[index] = Container(marker(0xa, value.size), refs)
                }
                is Map<*, *> -> {
                    val entries = value.entries.toList()
                    val keyRefs = entries.map { add(it.key.toString()) }.toIntArray()
                    val valueRefs = entries.map { add(it.value) }.toIntArray()
                    nodes[index] = Container(marker(0xd, entries.size), keyRefs + valueRefs)
                }
                else -> throw IllegalArgumentException("bplist: unsupported value $value")
            }
            return index
        }

        val topIndex = add(root)
        val refSize = when {
            nodes.size > 0xffff -> 4
            nodes.size > 0xff -> 2
            else -> 1
        }

        val parts = ArrayList<ByteArray>(nodes.size + 2)
        parts.add(magic)
        var cursor = magic.size
        val offsets = ArrayList<Int>(nodes.size)
        for (node in nodes) {
            offsets.add(cursor)
            val serialized = when (node) {
                is Leaf -> node.body
                is Container -> node.head + refBytes(node.refs, refSize)
            }
            parts.add(serialized)
            cursor += serialized.size
        }

        val offsetTableOffset = cursor
        val offsetSize = when {
            cursor > 0xffff -> 4
            cursor > 0xff -> 2
            else -> 1
        }
        for (offset in offsets) parts.add(bigEndian(offset.toLong(), offsetSize))

        val trailer = ByteArray(32)
        trailer[6] = offsetSize.toByte()
        trailer[7] = refSize.toByte()
        writeBigEndian(trailer, 8, nodes.size.toLong(), 8)
        writeBigEndian(trailer, 16, topIndex.toLong(), 8)
        writeBigEndian(trailer, 24, offsetTableOffset.toLong(), 8)
        parts.add(trailer)
        return concatBytes(*parts.toTypedArray())
    }

    /** One decode: the objects before [end], at most [MAX_DEPTH] levels and [MAX_OBJECTS_READ] reads. */
    private class Reader(val bytes: ByteArray, val offsets: LongArray, val refSize: Int, val end: Int) {
        private var reads = 0

        fun read(index: Int, depth: Int): Any? {
            require(index in offsets.indices) { "bplist: bad reference $index" }
            require(depth <= MAX_DEPTH) { "bplist: nested deeper than $MAX_DEPTH" }
            require(++reads <= MAX_OBJECTS_READ) { "bplist: more than $MAX_OBJECTS_READ objects" }
            var position = offsets[index].toInt()
            val markerByte = bytes[position].toInt() and 0xff
            val type = markerByte ushr 4
            val nibble = markerByte and 0x0f
            position++

            /** A count of [unit]-byte items that must fit before [end]. */
            fun readCount(unit: Int): Int {
                var count = nibble.toLong()
                if (nibble == 0x0f) {
                    val sizeMarker = bytes[position].toInt() and 0xff
                    require(sizeMarker ushr 4 == 0x1 && sizeMarker and 0x0f <= 3) { "bplist: bad count" }
                    val intBytes = 1 shl (sizeMarker and 0x0f)
                    count = readBigEndianLong(bytes, (position + 1).toLong(), intBytes)
                    position += 1 + intBytes
                }
                require(count >= 0 && count <= (end - position) / unit) { "bplist: count $count past the end" }
                return count.toInt()
            }

            return when (type) {
                0x0 -> when (nibble) {
                    0x08 -> false
                    0x09 -> true
                    else -> throw IllegalArgumentException("bplist: unsupported primitive 0x0$nibble")
                }
                0x1 -> {
                    require(nibble <= 4) { "bplist: bad integer size" }
                    val size = 1 shl nibble
                    require(size <= end - position) { "bplist: integer past the end" }
                    readBigEndianLong(bytes, position.toLong(), size)
                }
                0x2 -> {
                    val size = 1 shl nibble
                    require(size <= end - position) { "bplist: real past the end" }
                    when (size) {
                        4 -> Float.fromBits(readBigEndianLong(bytes, position.toLong(), size).toInt())
                        8 -> Double.fromBits(readBigEndianLong(bytes, position.toLong(), size))
                        else -> throw IllegalArgumentException("bplist: unsupported real size $size")
                    }
                }
                0x4 -> {
                    val count = readCount(1)
                    bytes.copyOfRange(position, position + count)
                }
                0x5 -> {
                    val count = readCount(1)
                    String(bytes, position, count, Charsets.US_ASCII)
                }
                0x6 -> {
                    val count = readCount(2)
                    String(bytes, position, count * 2, Charsets.UTF_16BE)
                }
                0xa -> {
                    val count = readCount(refSize)
                    val array = ArrayList<Any?>(count)
                    for (i in 0 until count) {
                        val reference = readBigEndianLong(bytes, position + i.toLong() * refSize, refSize)
                        array.add(read(reference.coerceAtMost(Int.MAX_VALUE.toLong()).toInt(), depth + 1))
                    }
                    array
                }
                0xd -> {
                    val count = readCount(2 * refSize)
                    val dict = LinkedHashMap<String, Any?>(count)
                    for (i in 0 until count) {
                        val keyReference = readBigEndianLong(bytes, position + i.toLong() * refSize, refSize)
                        val valueReference =
                            readBigEndianLong(bytes, position + (count + i).toLong() * refSize, refSize)
                        dict[read(keyReference.coerceAtMost(Int.MAX_VALUE.toLong()).toInt(), depth + 1).toString()] =
                            read(valueReference.coerceAtMost(Int.MAX_VALUE.toLong()).toInt(), depth + 1)
                    }
                    dict
                }
                else -> throw IllegalArgumentException("bplist: unsupported object type 0x${type.toString(16)}")
            }
        }
    }

    private fun encodeString(value: String): ByteArray {
        val ascii = value.all { it.code <= 0x7f }
        return if (ascii) {
            marker(0x5, value.length) + value.toByteArray(Charsets.US_ASCII)
        } else {
            marker(0x6, value.length) + value.toByteArray(Charsets.UTF_16BE)
        }
    }

    private fun encodeInt(number: Long): ByteArray {
        val size = when {
            number > 0xffffffffL -> 8
            number > 0xffffL -> 4
            number > 0xffL -> 2
            else -> 1
        }
        val log = when (size) {
            8 -> 3
            4 -> 2
            2 -> 1
            else -> 0
        }
        return byteArrayOf((0x10 or log).toByte()) + bigEndian(number, size)
    }

    private fun encodeUnsignedInt(number: java.math.BigInteger): ByteArray {
        val size = when {
            number.bitLength() > 32 -> 8
            number.bitLength() > 16 -> 4
            number.bitLength() > 8 -> 2
            else -> 1
        }
        val log = when (size) {
            8 -> 3
            4 -> 2
            2 -> 1
            else -> 0
        }
        val raw = number.toByteArray()
        return byteArrayOf((0x10 or log).toByte()) + raw.copyOfRange(raw.size - size, raw.size)
    }

    private fun marker(type: Int, count: Int): ByteArray {
        if (count < 0x0f) return byteArrayOf(((type shl 4) or count).toByte())
        val size = when {
            count > 0xffff -> 4
            count > 0xff -> 2
            else -> 1
        }
        val log = when (size) {
            4 -> 2
            2 -> 1
            else -> 0
        }
        return byteArrayOf(((type shl 4) or 0x0f).toByte(), (0x10 or log).toByte()) +
            bigEndian(count.toLong(), size)
    }

    private fun refBytes(refs: IntArray, refSize: Int): ByteArray {
        val output = ByteArray(refs.size * refSize)
        for (index in refs.indices) writeBigEndian(output, index * refSize, refs[index].toLong(), refSize)
        return output
    }

    private fun bigEndian(value: Long, size: Int): ByteArray {
        val output = ByteArray(size)
        writeBigEndian(output, 0, value, size)
        return output
    }

    private fun writeBigEndian(target: ByteArray, offset: Int, value: Long, size: Int) {
        var current = value
        for (index in size - 1 downTo 0) {
            target[offset + index] = (current and 0xff).toByte()
            current = current ushr 8
        }
    }

    private fun readBigEndianLong(bytes: ByteArray, offset: Long, size: Int): Long {
        var value = 0L
        var base = offset.toInt()
        for (index in 0 until size) {
            value = (value shl 8) or (bytes[base + index].toLong() and 0xffL)
        }
        return value
    }

    private sealed class Node
    private class Leaf(val body: ByteArray) : Node()
    private class Container(val head: ByteArray, val refs: IntArray) : Node()
}
