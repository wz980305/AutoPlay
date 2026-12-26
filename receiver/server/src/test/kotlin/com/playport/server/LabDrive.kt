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
import java.util.concurrent.TimeUnit
import javax.net.ssl.SSLContext
import javax.net.ssl.X509TrustManager
import kotlin.system.exitProcess

/**
 * The iPhone and the car's page beside the real box software (box/tests/lab/box_lab.py, review 2026-12-22): waits for the
 * box's invitation on a Unix socket that stands in for Bluetooth, joins its "Wi-Fi", brings CarPlay up, opens the page,
 * touches it, and changes the size once; then ends CarPlay on the box's own page and asks for it again on the CarPlay
 * page (2026-12-27). With "without-identity" the box has no identity files at first: the page says so, and starts to
 * work once they are there. Prints "<seconds since the start> <what>" lines for box_lab.py; ends with 0 when all of it
 * happened. Not run by itself.
 */
internal object LabDrive {
    private const val BOX = "100.96.0.1"
    private const val PAGE = "https://$BOX:18443"
    private const val SETTINGS = "http://$BOX:18080"

    @JvmStatic fun main(args: Array<String>) {
        if (args[0] == "identity") return LabIdentity.write(Path.of(args[1]))
        val (lab, began, mac) = args
        fun say(what: String) { println("%.2f %s".format(System.nanoTime() / 1e9 - began.toDouble(), what)); System.out.flush() }
        try {
            if (args.getOrNull(4) == "without-identity") withoutIdentity(Path.of(lab), ::say)
            drive(Path.of(lab), mac, (args[3].toDouble() * 1000).toLong(), ::say)
        } catch (error: Throwable) {
            say("failed: $error")
            error.printStackTrace(System.out)
            exitProcess(1)
        }
        exitProcess(0)
    }

    private fun open(): LabPage {
        val token = Regex("[0-9a-f]{32}").find(get("$PAGE/receiver-access.json"))!!.value
        return LabPage(URI("${PAGE.replace("https", "wss")}/ws?token=$token&page=lab"), car)
    }

    /** The page is there without them, says what is missing, and hears it when the box starts again with them. */
    private fun withoutIdentity(lab: Path, say: (String) -> Unit) {
        val page = eventually(20_000) { open() }
        check("\"lacks\":\"identity\"" in checkNotNull(page.says("\"hello\"")) { "the page was not greeted" }) { "the page did not say that the identity is missing" }
        check("缺少 CarPlay 认证文件" in get("$SETTINGS/")) { "the box page did not say that the identity is missing" }
        say("told that the identity is missing")
        Files.move(lab.resolve("identity-away"), lab.resolve("root/identity/offline-mfi"))
        say("identity put in place")
        check(page.gone.await(20, TimeUnit.SECONDS)) { "the box did not start again with the identity" }
    }

    private fun <T> eventually(millis: Long, attempt: () -> T): T {
        val deadline = System.nanoTime() + millis * 1_000_000
        while (true) runCatching(attempt).onSuccess { return it }.onFailure { if (System.nanoTime() > deadline) throw it; Thread.sleep(250) }
    }

    private fun drive(lab: Path, mac: String, joinMillis: Long, say: (String) -> Unit) {
        warm()
        val keys = known(lab.resolve("lab-phone.keys"))
        val radio = ServerSocketChannel.open(StandardProtocolFamily.UNIX).bind(UnixDomainSocketAddress.of(lab.resolve("bluetooth.sock")))
        lateinit var page: LabPage
        for (round in 1..3) {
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
                page = open()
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
                val token = Regex("[0-9a-f]{32}").find(get("$PAGE/receiver-access.json"))!!.value
                val body = """{"width":1184,"height":920,"fps":30,"uiScale":${if (width == 205L) 85 else 100},"realWidthMm":205,"reason":"manual"}"""
                check(car.send(HttpRequest.newBuilder(URI("$PAGE/api/display?token=$token")).POST(HttpRequest.BodyPublishers.ofString(body)).build(),
                    HttpResponse.BodyHandlers.ofString()).statusCode() == 200)
            } else {
                checkNotNull(page.says("\"sessionActive\":true", 5_000)) { "the page did not hear of the new session" }
                screen.frame(byteArrayOf(0x65) + ByteArray(40_000), 33)
                checkNotNull(page.next(Wire.VIDEO_FRAME)) { "no picture on the page after the size change" }
                say(if (round == 2) "picture at the new size" else "picture again")
                if (round == 2) endedOnTheBoxPage(radio, page, say) else Thread.sleep(11_000)   // until the box has written what happened into its record
            }
        }
    }

    /** The owner ends CarPlay on the box's page, which the box obeys and keeps to, and asks for it again on the CarPlay page. */
    private fun endedOnTheBoxPage(radio: ServerSocketChannel, page: LabPage, say: (String) -> Unit) {
        val settings = eventually(15_000) { get("$SETTINGS/").also { check("name=action value=end" in it) { "the box page shows no CarPlay in use" } } }
        val nonce = Regex("""name=nonce value="([^"]+)"""").find(settings)!!.groupValues[1]
        val answer = car.send(HttpRequest.newBuilder(URI("$SETTINGS/pair")).header("Content-Type", "application/x-www-form-urlencoded")
            .POST(HttpRequest.BodyPublishers.ofString("nonce=$nonce&action=end")).build(), HttpResponse.BodyHandlers.ofString())
        val where = answer.headers().firstValue("Location").orElse("")
        check(answer.statusCode() == 303 && where == "/?m=") { "the box page could not end CarPlay: ${answer.statusCode()} $where" }
        checkNotNull(page.says("\"ended\":true", 5_000)) { "the page did not hear that CarPlay was ended" }
        say("ended on the box page")
        radio.configureBlocking(false)
        repeat(40) { check(radio.accept() == null) { "invited again although CarPlay was ended" }; Thread.sleep(100) }
        radio.configureBlocking(true)
        page.say("""{"type":"invite","tapped":true}""")
        say("asked for it again")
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
