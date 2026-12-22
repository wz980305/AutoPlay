package com.playport.server

import com.shilapi.xcertplay.airplay.AirPlayCrypto
import java.net.InetAddress
import java.net.StandardProtocolFamily
import java.net.URI
import java.net.UnixDomainSocketAddress
import java.net.http.HttpClient
import java.net.http.HttpRequest
import java.net.http.HttpResponse
import java.nio.ByteBuffer
import java.nio.channels.ServerSocketChannel
import java.nio.file.Files
import java.nio.file.Path
import java.security.cert.X509Certificate
import java.util.HexFormat
import javax.net.ssl.SSLContext
import javax.net.ssl.X509TrustManager
import kotlin.system.exitProcess

/**
 * The iPhone and the car's page beside the real box software (box/tests/lab/box_lab.py, review 2026-12-22): waits for the
 * box's invitation on a Unix socket that stands in for Bluetooth, joins its "Wi-Fi", brings CarPlay up, opens the page,
 * touches it, and changes the size once. Prints "<seconds since the start> <what>" lines for box_lab.py; ends with 0
 * when all of it happened. Not run by itself.
 */
internal object LabDrive {
    private const val BOX = "100.96.0.1"
    private const val PAGE = "https://$BOX:18443"

    @JvmStatic fun main(args: Array<String>) {
        if (args[0] == "identity") return LabIdentity.write(Path.of(args[1]))
        val (lab, began, mac) = args
        fun say(what: String) { println("%.2f %s".format(System.nanoTime() / 1e9 - began.toDouble(), what)); System.out.flush() }
        try {
            drive(Path.of(lab), mac, (args[3].toDouble() * 1000).toLong(), ::say)
        } catch (error: Throwable) {
            say("failed: $error")
            error.printStackTrace(System.out)
            exitProcess(1)
        }
        exitProcess(0)
    }

    private fun drive(lab: Path, mac: String, joinMillis: Long, say: (String) -> Unit) {
        warm()
        val keys = known(lab.resolve("lab-phone.keys"))
        val radio = ServerSocketChannel.open(StandardProtocolFamily.UNIX).bind(UnixDomainSocketAddress.of(lab.resolve("bluetooth.sock")))
        lateinit var page: LabPage
        for (round in 1..2) {
            val invited = invitation(radio)
            invited.accept()
            invited.handoff()
            say("invitation accepted")
            if (round == 1) {
                Thread.sleep(joinMillis)
                Files.writeString(lab.resolve("joined"), mac)
            }
            val phone = LabPhone(InetAddress.getByName(BOX), 7000, keys)
            phone.info()
            if (keys.receiver == null) phone.pairSetup().also { remember(lab.resolve("lab-phone.keys"), keys) }
            phone.pairVerify()
            phone.authSetup()
            val width = ((phone.info()["displays"] as List<*>).first() as Map<*, *>)["widthPhysical"]
            phone.setup()
            val screen = phone.screen()
            val tunnel = phone.tunnel()
            phone.record()
            tunnel.accept()
            say("live")
            screen.config()
            screen.frame(byteArrayOf(0x65) + ByteArray(40_000), 0)
            if (round == 1) {
                val token = Regex("[0-9a-f]{32}").find(get("$PAGE/receiver-access.json"))!!.value
                page = LabPage(URI("${PAGE.replace("https", "wss")}/ws?token=$token&page=lab"), car)
                check("\"sessionActive\":true" in checkNotNull(page.says("\"hello\"")) { "the page was not greeted" })
                screen.frame(byteArrayOf(0x65) + ByteArray(40_000), 33)
                checkNotNull(page.next(Wire.VIDEO_FRAME)) { "no picture on the page" }
                say("picture on the page")
                page.say("""{"type":"touch","contacts":[{"id":1,"x":0.5,"y":0.25,"down":true}]}""")
                page.say("""{"type":"touch","contacts":[{"id":1,"x":0.5,"y":0.25,"down":false}]}""")
                checkNotNull(phone.event("hidSendReport")) { "no touch at the phone" }
                say("touch at the phone")
                // For the record the box keeps (every 10 s), and for the certificate's sake.
                Files.write(lab.resolve("certificate.der"), certificate.encoded)
                Thread.sleep(3_000)
                say("another size")
                val body = """{"width":1184,"height":920,"fps":30,"uiScale":${if (width == 205L) 85 else 100},"realWidthMm":205,"reason":"manual"}"""
                check(car.send(HttpRequest.newBuilder(URI("$PAGE/api/display?token=$token")).POST(HttpRequest.BodyPublishers.ofString(body)).build(),
                    HttpResponse.BodyHandlers.ofString()).statusCode() == 200)
            } else {
                checkNotNull(page.says("\"sessionActive\":true", 5_000)) { "the page did not hear of the new session" }
                screen.frame(byteArrayOf(0x65) + ByteArray(40_000), 33)
                checkNotNull(page.next(Wire.VIDEO_FRAME)) { "no picture on the page after the size change" }
                say("picture at the new size")
                Thread.sleep(11_000)   // until the box has written what happened into its record
            }
        }
    }

    private fun invitation(radio: ServerSocketChannel): LabIap2 {
        val link = radio.accept()
        val phone = LabIap2(link) { bytes -> ByteBuffer.wrap(bytes).let { while (it.hasRemaining()) link.write(it) } }
        Thread({
            val chunk = ByteBuffer.allocate(8192)
            runCatching { while (true) { chunk.clear(); val count = link.read(chunk); if (count < 0) break; phone.receive(chunk.array().copyOf(count)) } }
        }, "lab-bluetooth").apply { isDaemon = true; start() }
        return phone.start()
    }

    /** The phone keeps its keys between runs, as an iPhone does: the box knows it the second time. */
    private fun known(file: Path): LabPhone.Keys {
        if (!Files.exists(file)) return LabPhone.Keys("LAB-PHONE")
        val (privateKey, publicKey, receiver) = Files.readAllLines(file).map(HexFormat.of()::parseHex)
        return LabPhone.Keys("LAB-PHONE", AirPlayCrypto.Ed25519KeyPair(privateKey, publicKey)).apply { this.receiver = receiver }
    }
    private fun remember(file: Path, keys: LabPhone.Keys) {
        Files.write(file, listOf(keys.own.privateKey, keys.own.publicKey, keys.receiver!!).map(HexFormat.of()::formatHex))
    }

    /** An iPhone is never cold: this side's cryptography runs once before it is timed. */
    private fun warm() = repeat(100) {
        val one = AirPlayCrypto.x25519Generate()
        val key = AirPlayCrypto.hkdfSha512(AirPlayCrypto.x25519Shared(one.privateKey, AirPlayCrypto.x25519Generate().publicKey), ByteArray(8), ByteArray(8))
        val pair = AirPlayCrypto.ed25519Generate()
        check(AirPlayCrypto.ed25519Verify(pair.publicKey, key, AirPlayCrypto.ed25519Sign(pair.privateKey, key)))
        AirPlayCrypto.chachaOpen(key, AirPlayCrypto.nonce64(0), AirPlayCrypto.chachaSeal(key, AirPlayCrypto.nonce64(0), ByteArray(4_000), ByteArray(2)), ByteArray(2))
    }

    private lateinit var certificate: X509Certificate
    /** A browser told to go on past the certificate warning. box_lab.py turns the check of the name off as well. */
    private val car: HttpClient = HttpClient.newBuilder().sslContext(SSLContext.getInstance("TLS").apply {
        init(null, arrayOf(object : X509TrustManager {
            override fun checkClientTrusted(chain: Array<X509Certificate>, type: String) = Unit
            override fun checkServerTrusted(chain: Array<X509Certificate>, type: String) { certificate = chain[0] }
            override fun getAcceptedIssuers() = arrayOf<X509Certificate>()
        }), null)
    }).build()
    private fun get(url: String): String = car.send(HttpRequest.newBuilder(URI(url)).build(), HttpResponse.BodyHandlers.ofString()).body()
}
