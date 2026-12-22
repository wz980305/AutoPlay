package com.playport.server

import com.shilapi.xcertplay.airplay.AirPlayCrypto
import com.shilapi.xcertplay.airplay.BplistCodec
import com.shilapi.xcertplay.airplay.ControlCipher
import com.shilapi.xcertplay.airplay.Tlv8Codec
import com.shilapi.xcertplay.airplay.Tlv8Item
import java.io.Closeable
import java.io.InputStream
import java.math.BigInteger
import java.net.InetAddress
import java.net.Socket
import java.security.SecureRandom
import java.util.concurrent.LinkedBlockingQueue
import java.util.concurrent.TimeUnit

/**
 * The iPhone's side of wireless CarPlay once it is on the box's Wi-Fi, as far as the receiver takes part in it
 * (review 2026-12-22): pair-setup with the fixed code, pair-verify, the encrypted control channel, /info, the MFi
 * step, SETUP, the event channel and a screen stream. With it the real receiver is tested as a whole, from the
 * phone's connection to the page and back (EndToEndTest). Written from the receiver's own side of the protocol: what
 * an iPhone does beyond that (its timeouts, the order it insists on) still needs an iPhone.
 */
internal class LabPhone(private val host: InetAddress, private val port: Int, private val keys: Keys = Keys()) : Closeable {
    /** What an iPhone keeps between connections: its long-term key and the receiver's, known after pair-setup. */
    class Keys(val id: String = "LAB-PHONE-" + System.nanoTime(), val own: AirPlayCrypto.Ed25519KeyPair = AirPlayCrypto.ed25519Generate()) {
        var receiver: ByteArray? = null
    }

    data class Response(val status: Int, val headers: Map<String, String>, val body: ByteArray)

    /** A message on the event channel, with when it arrived. */
    data class Event(val body: Map<*, *>, val atNanos: Long)

    private val socket = Socket(host, port).apply { tcpNoDelay = true; soTimeout = 10_000 }
    private val input = socket.getInputStream()
    private var cipher: ControlCipher? = null
    private var plain = ByteArray(0)
    private var sealed = ByteArray(0)
    private var cseq = 0
    private var shared = ByteArray(0)
    private var eventSocket: Socket? = null
    private val streams = ArrayList<Closeable>()
    @Volatile private var iap: LabIap2? = null
    val events = LinkedBlockingQueue<Event>()

    fun request(method: String, path: String, body: ByteArray = ByteArray(0), type: String = "application/x-apple-binary-plist"): Response {
        val head = "$method $path RTSP/1.0\r\nCSeq: ${++cseq}\r\n" +
            (if (body.isEmpty()) "" else "Content-Type: $type\r\nContent-Length: ${body.size}\r\n") + "\r\n"
        val wire = head.toByteArray(Charsets.US_ASCII) + body
        socket.getOutputStream().apply { write(cipher?.encrypt(wire) ?: wire); flush() }
        return response()
    }

    private fun response(): Response {
        while (true) {
            val end = plain.indexOf("\r\n\r\n".toByteArray())
            if (end >= 0) {
                val lines = String(plain, 0, end, Charsets.US_ASCII).split("\r\n")
                val headers = lines.drop(1).associate { it.substringBefore(':').lowercase() to it.substringAfter(':').trim() }
                val length = headers["content-length"]?.toInt() ?: 0
                val start = end + 4
                if (plain.size >= start + length) {
                    val body = plain.copyOfRange(start, start + length)
                    plain = plain.copyOfRange(start + length, plain.size)
                    return Response(lines[0].split(" ")[1].toInt(), headers, body)
                }
            }
            val chunk = ByteArray(64 * 1024)
            val count = input.read(chunk)
            check(count >= 0) { "the receiver closed the connection" }
            val got = chunk.copyOf(count)
            val open = cipher
            if (open == null) plain += got else {
                sealed += got
                val decrypted = open.decrypt(sealed)
                sealed = decrypted.rest
                plain += decrypted.data
            }
        }
    }

    private fun pairing(path: String, vararg items: Tlv8Item): Map<Int, ByteArray> {
        val answer = request("POST", path, Tlv8Codec.encode(items.toList()), "application/pairing+tlv8")
        check(answer.status == 200) { "$path answered ${answer.status}" }
        val tlv = Tlv8Codec.decode(answer.body)
        check(TYPE_ERROR !in tlv) { "$path refused at state ${tlv[TYPE_STATE]?.firstOrNull()}" }
        return tlv
    }

    /** SRP-6a with the fixed setup code (RFC 5054, 3072 bits, SHA-512), then the long-term keys both ways. */
    fun pairSetup(code: String = "3939") {
        val m2 = pairing("/pair-setup", Tlv8Item(TYPE_STATE, byteArrayOf(1)), Tlv8Item(TYPE_METHOD, byteArrayOf(0)))
        val salt = m2.getValue(TYPE_SALT)
        val publicB = BigInteger(1, m2.getValue(TYPE_PUBLIC_KEY))
        val secret = BigInteger(256, SecureRandom())
        val publicA = G.modPow(secret, N)
        val user = "Pair-Setup".toByteArray()
        val x = number(sha(salt, sha(user, ":".toByteArray(), code.toByteArray())))
        val u = number(sha(padded(publicA), padded(publicB)))
        val k = number(sha(unsigned(N), padded(G)))
        val s = (publicB - k * G.modPow(x, N)).mod(N).modPow(secret + u * x, N)
        val key = sha(padded(s))
        val group = sha(unsigned(N)).zip(sha(unsigned(G))) { a, b -> (a.toInt() xor b.toInt()).toByte() }.toByteArray()
        val proof = sha(group, sha(user), salt, padded(publicA), padded(publicB), key)
        val m4 = pairing("/pair-setup", Tlv8Item(TYPE_STATE, byteArrayOf(3)), Tlv8Item(TYPE_PUBLIC_KEY, padded(publicA)), Tlv8Item(TYPE_PROOF, proof))
        check(m4.getValue(TYPE_PROOF).contentEquals(sha(padded(publicA), proof, key))) { "the receiver does not know the code" }

        val id = keys.id.toByteArray()
        val signed = hkdf(key, "Pair-Setup-Controller-Sign-Salt", "Pair-Setup-Controller-Sign-Info") + id + keys.own.publicKey
        val sub = Tlv8Codec.encode(listOf(Tlv8Item(TYPE_IDENTIFIER, id), Tlv8Item(TYPE_PUBLIC_KEY, keys.own.publicKey),
            Tlv8Item(TYPE_SIGNATURE, AirPlayCrypto.ed25519Sign(keys.own.privateKey, signed))))
        val sealKey = hkdf(key, "Pair-Setup-Encrypt-Salt", "Pair-Setup-Encrypt-Info")
        val m6 = pairing("/pair-setup", Tlv8Item(TYPE_STATE, byteArrayOf(5)),
            Tlv8Item(TYPE_ENCRYPTED_DATA, AirPlayCrypto.chachaSeal(sealKey, AirPlayCrypto.nonceLabel("PS-Msg05"), sub)))
        val receiver = Tlv8Codec.decode(AirPlayCrypto.chachaOpen(sealKey, AirPlayCrypto.nonceLabel("PS-Msg06"), m6.getValue(TYPE_ENCRYPTED_DATA)))
        keys.receiver = receiver.getValue(TYPE_PUBLIC_KEY)
    }

    /** Proves each side to the other and turns the control channel's encryption on. */
    fun pairVerify() {
        val pair = AirPlayCrypto.x25519Generate()
        val m2 = pairing("/pair-verify", Tlv8Item(TYPE_STATE, byteArrayOf(1)), Tlv8Item(TYPE_PUBLIC_KEY, pair.publicKey))
        val peer = m2.getValue(TYPE_PUBLIC_KEY)
        shared = AirPlayCrypto.x25519Shared(pair.privateKey, peer)
        val sealKey = hkdf(shared, "Pair-Verify-Encrypt-Salt", "Pair-Verify-Encrypt-Info")
        val sub = Tlv8Codec.decode(AirPlayCrypto.chachaOpen(sealKey, AirPlayCrypto.nonceLabel("PV-Msg02"), m2.getValue(TYPE_ENCRYPTED_DATA)))
        val receiver = checkNotNull(keys.receiver) { "pair-setup first" }
        check(AirPlayCrypto.ed25519Verify(receiver, peer + sub.getValue(TYPE_IDENTIFIER) + pair.publicKey, sub.getValue(TYPE_SIGNATURE))) {
            "not the receiver this phone paired with"
        }
        val id = keys.id.toByteArray()
        val answer = Tlv8Codec.encode(listOf(Tlv8Item(TYPE_IDENTIFIER, id),
            Tlv8Item(TYPE_SIGNATURE, AirPlayCrypto.ed25519Sign(keys.own.privateKey, pair.publicKey + id + peer))))
        pairing("/pair-verify", Tlv8Item(TYPE_STATE, byteArrayOf(3)),
            Tlv8Item(TYPE_ENCRYPTED_DATA, AirPlayCrypto.chachaSeal(sealKey, AirPlayCrypto.nonceLabel("PV-Msg03"), answer)))
        cipher = ControlCipher(readKey = hkdf(shared, "Control-Salt", "Control-Read-Encryption-Key"),
            writeKey = hkdf(shared, "Control-Salt", "Control-Write-Encryption-Key"))
    }

    @Suppress("UNCHECKED_CAST")
    fun info(): Map<String, Any?> = BplistCodec.decode(request("GET", "/info").body) as Map<String, Any?>

    /** The MFi step's answer: the accessory's public key, certificate and sealed signature. */
    fun authSetup(): ByteArray =
        request("POST", "/auth-setup", byteArrayOf(1) + AirPlayCrypto.x25519Generate().publicKey, "application/octet-stream").body

    /** The first SETUP (who this phone is), then the event channel it opens to the port the answer names. */
    fun setup(name: String = "Lab iPhone", ios: String = "26.2") {
        val answer = request("SETUP", "rtsp://lab/1", BplistCodec.encode(linkedMapOf("name" to name, "deviceID" to "02:00:00:00:00:0A",
            "macAddress" to "02:00:00:00:00:0B", "model" to "iPhone17,1", "osVersion" to ios, "sourceVersion" to "900.1", "timingPort" to 0L)))
        check(answer.status == 200)
        val events = Socket(host, ((BplistCodec.decode(answer.body) as Map<*, *>)["eventPort"] as Number).toInt()).apply { tcpNoDelay = true }
        eventSocket = events
        val read = ControlCipher(hkdf(shared, "Events-Salt", "Events-Write-Encryption-Key"), hkdf(shared, "Events-Salt", "Events-Read-Encryption-Key"))
        Thread({ runCatching { readEvents(events.getInputStream(), read) } }, "lab-phone-events").apply { isDaemon = true; start() }
    }

    private fun readEvents(input: InputStream, cipher: ControlCipher) {
        var sealed = ByteArray(0)
        var plain = ByteArray(0)
        val chunk = ByteArray(16 * 1024)
        while (true) {
            val count = input.read(chunk)
            if (count < 0) return
            val at = System.nanoTime()
            sealed += chunk.copyOf(count)
            val decrypted = cipher.decrypt(sealed)
            sealed = decrypted.rest
            plain += decrypted.data
            while (true) {
                val end = plain.indexOf("\r\n\r\n".toByteArray())
                if (end < 0) break
                val length = Regex("(?i)content-length: *(\\d+)").find(String(plain, 0, end, Charsets.US_ASCII))!!.groupValues[1].toInt()
                if (plain.size < end + 4 + length) break
                val body = BplistCodec.decode(plain.copyOfRange(end + 4, end + 4 + length)) as Map<*, *>
                if (body["type"] == "iAPSendMessage") iap?.receive((body["params"] as Map<*, *>)["data"] as ByteArray) else events.add(Event(body, at))
                plain = plain.copyOfRange(end + 4 + length, plain.size)
            }
        }
    }

    /** The next event of [type] ("hidSendReport", "forceKeyFrame", ...), or null within [millis]. */
    fun event(type: String, millis: Long = 3_000): Event? {
        val deadline = System.nanoTime() + millis * 1_000_000
        while (true) {
            val left = deadline - System.nanoTime()
            val event = if (left > 0) events.poll(left, TimeUnit.NANOSECONDS) else null
            if (event == null || event.body["type"] == type) return event
        }
    }

    /** A screen stream (type 110): the port the receiver gives, sealed with this connection's key. */
    fun screen(connection: Long = 7L): Screen {
        val answer = request("SETUP", "rtsp://lab/1", BplistCodec.encode(linkedMapOf("streams" to
            listOf(linkedMapOf("type" to 110L, "streamConnectionID" to connection)))))
        check(answer.status == 200)
        val stream = ((BplistCodec.decode(answer.body) as Map<*, *>)["streams"] as List<*>).first() as Map<*, *>
        return Screen(Socket(host, (stream["dataPort"] as Number).toInt()).apply { tcpNoDelay = true },
            hkdf(shared, "DataStream-Salt$connection", "DataStream-Output-Encryption-Key")).also { streams.add(it) }
    }

    /** The iAP2 tunnel (type 130): the phone's bytes go in packages on a stream of their own, the box's answers come as events. */
    fun tunnel(seed: Long = 9L): LabIap2 {
        val answer = request("SETUP", "rtsp://lab/1", BplistCodec.encode(linkedMapOf("streams" to listOf(linkedMapOf("type" to 130L,
            "clientTypeUUID" to "E9459FD0-BCAD-4C45-820F-1E72447EF2F2", "seed" to seed, "streamConnectionID" to 11L)))))
        check(answer.status == 200)
        val stream = ((BplistCodec.decode(answer.body) as Map<*, *>)["streams"] as List<*>).first() as Map<*, *>
        val key = hkdf(shared, "DataStream-Salt$seed", "DataStream-Output-Encryption-Key")
        lateinit var data: Socket
        var counter = 0L
        val link = LabIap2 { bytes ->
            val size = 32 + bytes.size
            val plain = ByteArray(size).also { head ->
                for (i in 0..3) head[i] = (size ushr (24 - 8 * i)).toByte()
                "comm".toByteArray().copyInto(head, 16)
                bytes.copyInto(head, 32)
            }
            val length = byteArrayOf(size.toByte(), (size ushr 8).toByte())
            data.getOutputStream().run { write(length + AirPlayCrypto.chachaSeal(key, AirPlayCrypto.nonce64(counter++), plain, length)); flush() }
        }.also { streams.add(it) }
        // The box speaks as soon as this connection is there, over the event channel: its first words need an ear.
        iap = link
        data = Socket(host, (stream["dataPort"] as Number).toInt()).apply { tcpNoDelay = true }.also { streams.add(it) }
        return link.start()
    }

    fun record() = check(request("RECORD", "rtsp://lab/1").status == 200)

    class Screen(private val socket: Socket, private val key: ByteArray) : Closeable {
        private var counter = 0L

        private fun header(opcode: Int, size: Int, ntp: Long) = ByteArray(128).also {
            for (i in 0..3) it[i] = (size ushr (8 * i)).toByte()
            it[4] = opcode.toByte()
            for (i in 0..7) it[8 + i] = (ntp ushr (8 * i)).toByte()
        }

        /** An avcC record (Baseline 3.0), sent in the clear as the iPhone does. */
        fun config(record: ByteArray = AVCC) = send(header(1, record.size, 0), record)

        /** One picture frame of [nal], stamped [millis] in the phone's own clock. */
        fun frame(nal: ByteArray, millis: Long) {
            val payload = byteArrayOf((nal.size ushr 24).toByte(), (nal.size ushr 16).toByte(), (nal.size ushr 8).toByte(), nal.size.toByte()) + nal
            val head = header(0, payload.size + 16, ((100L + millis / 1000) shl 32) or ((millis % 1000) * (1L shl 32) / 1000))
            send(head, AirPlayCrypto.chachaSeal(key, AirPlayCrypto.nonce64(counter++), payload, head))
        }

        private fun send(head: ByteArray, body: ByteArray) = socket.getOutputStream().run { write(head + body); flush() }
        override fun close() = socket.close()
    }

    /** Whether the receiver has closed the control connection (the page asked for another display, say). */
    fun closedByReceiver(millis: Int = 5_000): Boolean = try {
        socket.soTimeout = millis
        input.read() < 0
    } catch (_: java.net.SocketTimeoutException) { false } catch (_: java.net.SocketException) { true }

    override fun close() {
        streams.forEach { runCatching { it.close() } }
        runCatching { eventSocket?.close() }
        runCatching { socket.close() }
    }

    companion object {
        private const val TYPE_METHOD = 0x00
        private const val TYPE_IDENTIFIER = 0x01
        private const val TYPE_SALT = 0x02
        private const val TYPE_PUBLIC_KEY = 0x03
        private const val TYPE_PROOF = 0x04
        private const val TYPE_ENCRYPTED_DATA = 0x05
        private const val TYPE_STATE = 0x06
        private const val TYPE_ERROR = 0x07
        private const val TYPE_SIGNATURE = 0x0a
        val AVCC = byteArrayOf(1, 66, 0, 30, -1, -31, 0, 4, 0x67, 66, 0, 30, 1, 0, 2, 0x68, 0)

        /** RFC 5054's 3072-bit group. */
        private val N = BigInteger(
            "FFFFFFFFFFFFFFFFC90FDAA22168C234C4C6628B80DC1CD129024E088A67CC74020BBEA63B139B22514A08798E3404DDEF9519B3CD3A431B" +
                "302B0A6DF25F14374FE1356D6D51C245E485B576625E7EC6F44C42E9A637ED6B0BFF5CB6F406B7EDEE386BFB5A899FA5AE9F24117C4B1FE6" +
                "49286651ECE45B3DC2007CB8A163BF0598DA48361C55D39A69163FA8FD24CF5F83655D23DCA3AD961C62F356208552BB9ED529077096966D" +
                "670C354E4ABC9804F1746C08CA18217C32905E462E36CE3BE39E772C180E86039B2783A2EC07A28FB5C55DF06F4C52C9DE2BCBF695581718" +
                "3995497CEA956AE515D2261898FA051015728E5A8AAAC42DAD33170D04507A33A85521ABDF1CBA64ECFB850458DBEF0A8AEA71575D060C7D" +
                "B3970F85A6E1E4C7ABF5AE8CDB0933D71E8C94E04A25619DCEE3D2261AD2EE6BF12FFA06D98A0864D87602733EC86A64521F2B18177B200C" +
                "BBE117577A615D6C770988C0BAD946E208E24FA074E5AB3143DB5BFCE0FD108E4B82D120A93AD2CAFFFFFFFFFFFFFFFF", 16)
        private val G = BigInteger.valueOf(5)

        private fun sha(vararg parts: ByteArray) = AirPlayCrypto.sha512(*parts)
        private fun number(bytes: ByteArray) = BigInteger(1, bytes)
        private fun unsigned(value: BigInteger) = value.toByteArray().let { if (it.size > 1 && it[0] == 0.toByte()) it.copyOfRange(1, it.size) else it }
        private fun padded(value: BigInteger) = unsigned(value).let { ByteArray(maxOf(0, 384 - it.size)) + it }
        private fun hkdf(key: ByteArray, salt: String, info: String) = AirPlayCrypto.hkdfSha512(key, salt.toByteArray(), info.toByteArray())
        private fun ByteArray.indexOf(part: ByteArray): Int =
            (0..size - part.size).firstOrNull { at -> part.indices.all { this[at + it] == part[it] } } ?: -1
    }
}
