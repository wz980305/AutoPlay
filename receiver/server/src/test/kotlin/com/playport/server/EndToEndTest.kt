package com.playport.server

import com.shilapi.xcertplay.airplay.BplistCodec
import io.ktor.server.engine.embeddedServer
import io.ktor.server.netty.Netty
import kotlinx.coroutines.runBlocking
import org.bouncycastle.asn1.x500.X500Name
import org.bouncycastle.cert.jcajce.JcaX509v3CertificateBuilder
import org.bouncycastle.operator.jcajce.JcaContentSignerBuilder
import org.junit.After
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import java.io.ByteArrayOutputStream
import java.io.Closeable
import java.math.BigInteger
import java.net.InetAddress
import java.net.ServerSocket
import java.net.URI
import java.net.http.HttpClient
import java.net.http.HttpRequest
import java.net.http.HttpResponse
import java.net.http.WebSocket
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.nio.file.Files
import java.security.KeyPairGenerator
import java.security.spec.ECGenParameterSpec
import java.util.Date
import java.util.concurrent.CompletableFuture
import java.util.concurrent.CompletionStage
import java.util.concurrent.CountDownLatch
import java.util.concurrent.LinkedBlockingQueue
import java.util.concurrent.TimeUnit

/**
 * The receiver as a whole (review 2026-12-22): a phone (LabPhone) connects, pairs and streams a picture over loopback,
 * a page watches it and touches it. Until here every part had tests of its own and only a car or an iPhone in the
 * hand showed them working together.
 */
class EndToEndTest {
    private val loopback = InetAddress.getByName("127.0.0.1")
    private val dir = Files.createTempDirectory("autoplay-end-to-end")
    private val airPlayPort = ServerSocket(0, 1, loopback).use { it.localPort }
    private val config = ServerConfig(identityDir = dir.resolve("identity"), stateDir = dir.resolve("state"), bindAddress = "127.0.0.1",
        airPlayPort = airPlayPort, accessToken = TOKEN, displayWidth = 1184, displayHeight = 920, displayFps = 30, uiScale = 100,
        displayRealWidthMm = 205, mdns = "off")
    private val open = ArrayList<Closeable>()
    private var httpPort = 0

    @Before fun identity() = accessoryIdentity()

    /** The receiver as the box runs it, but on loopback and without the box's phone helper. */
    private fun start(config: ServerConfig = this.config) {
        val receiver = CarPlayServer(config, ConfigStore(config.stateDir)).also { open.add(it) }
        val http = embeddedServer(Netty, port = 0, host = "127.0.0.1") { receiver.hub.install(this, dir) }.start(false)
        open.add(Closeable { http.stop(0, 500) })
        httpPort = runBlocking { http.engine.resolvedConnectors().first().port }
        receiver.start()
    }

    @After fun stop() {
        open.asReversed().forEach { runCatching { it.close() } }
        dir.toFile().deleteRecursively()
    }

    /** A throwaway accessory key and self-signed certificate: nothing an iPhone would accept. */
    private fun accessoryIdentity() {
        val pair = KeyPairGenerator.getInstance("EC").apply { initialize(ECGenParameterSpec("secp256r1")) }.generateKeyPair()
        val name = X500Name("CN=AutoPlay synthetic test only")
        val certificate = JcaX509v3CertificateBuilder(name, BigInteger.ONE, Date(0), Date(4102444800000L), name, pair.public)
            .build(JcaContentSignerBuilder("SHA256withECDSA").build(pair.private))
        val directory = Files.createDirectories(config.mfiDirectory)
        Files.write(directory.resolve("identity.pk8"), pair.private.encoded)
        Files.write(directory.resolve("certificate.p7b"), certificate.encoded)
    }

    private fun phone(keys: LabPhone.Keys = LabPhone.Keys()) = LabPhone(loopback, airPlayPort, keys).also { open.add(it) }

    /** A page: what it was sent, and what it says. It answers the box's marks at once, as main.ts does. */
    private inner class Page : WebSocket.Listener, Closeable {
        val text = LinkedBlockingQueue<String>()
        val frames = LinkedBlockingQueue<Pair<ByteArray, Long>>()
        private val parts = ByteArrayOutputStream()
        private val words = StringBuilder()
        private var sending: CompletableFuture<*> = CompletableFuture.completedFuture(null)
        val gone = CountDownLatch(1)
        private val socket: WebSocket = HttpClient.newHttpClient().newWebSocketBuilder()
            .buildAsync(URI("ws://127.0.0.1:$httpPort/ws?token=$TOKEN&page=lab"), this).get(5, TimeUnit.SECONDS)

        override fun onOpen(ws: WebSocket) = ws.request(Long.MAX_VALUE)
        override fun onText(ws: WebSocket, data: CharSequence, last: Boolean): CompletionStage<*>? {
            words.append(data)
            if (!last) return null
            val message = words.toString().also { words.clear() }
            val mark = Regex("""\{"type":"mark","mark":(\d+)\}""").matchEntire(message)
            if (mark != null) send(ws, """{"type":"ack","mark":${mark.groupValues[1]}}""") else text.add(message)
            return null
        }
        /** One after the other: this client refuses a message while another is on its way. */
        @Synchronized private fun send(ws: WebSocket, json: String) = sending.thenCompose { ws.sendText(json, true) }.also { sending = it }
        override fun onClose(ws: WebSocket, code: Int, reason: String): CompletionStage<*>? { gone.countDown(); return null }
        override fun onError(ws: WebSocket, error: Throwable) = gone.countDown()
        override fun onBinary(ws: WebSocket, data: ByteBuffer, last: Boolean): CompletionStage<*>? {
            parts.write(ByteArray(data.remaining()).also { data.get(it) })
            if (last) frames.add(parts.toByteArray().also { parts.reset() } to System.nanoTime())
            return null
        }
        fun say(json: String) { send(socket, json).get(5, TimeUnit.SECONDS) }
        /** The next message of [kind] (Wire's first byte), or null within [millis]. */
        fun next(kind: Byte, millis: Long = 3_000): Pair<ByteArray, Long>? {
            val deadline = System.nanoTime() + millis * 1_000_000
            while (true) {
                val left = deadline - System.nanoTime()
                val frame = (if (left > 0) frames.poll(left, TimeUnit.NANOSECONDS) else null) ?: return null
                if (frame.first[0] == kind) return frame
            }
        }
        fun says(part: String, millis: Long = 3_000): String? {
            val deadline = System.nanoTime() + millis * 1_000_000
            while (true) {
                val left = deadline - System.nanoTime()
                val message = (if (left > 0) text.poll(left, TimeUnit.NANOSECONDS) else null) ?: return null
                if (part in message) return message
            }
        }
        override fun close() = socket.abort()
    }

    private fun page() = Page().also { open.add(it) }

    /** From the connection to a running session, the order an iPhone goes in. */
    private fun connect(phone: LabPhone, pair: Boolean = true): LabPhone.Screen {
        phone.info()
        if (pair) phone.pairSetup()
        phone.pairVerify()
        assertTrue("the MFi step has an answer", phone.authSetup().size > 100)
        phone.info()
        phone.setup()
        val screen = phone.screen()
        phone.record()
        screen.config()
        return screen
    }

    private fun touch(report: ByteArray): Triple<Boolean, Int, Int> =
        ByteBuffer.wrap(report).order(ByteOrder.LITTLE_ENDIAN).let { Triple(it.get(1) == 1.toByte(), it.getShort(2).toInt() and 0xffff, it.getShort(4).toInt() and 0xffff) }

    @Test fun aPhonesPictureReachesThePageAndThePagesTouchThePhone() {
        start()
        val page = page()
        assertFalse(page.says("\"hello\"")!!.contains("\"sessionActive\":true"))
        val phone = phone()
        val screen = connect(phone)
        assertNotNull("the page hears of the session", page.says("\"sessionActive\":true"))

        // The size the page is told is the one the phone was told, and the codec record is the phone's.
        val setup = page.next(Wire.VIDEO_CONFIG)!!.first
        assertArrayEquals(LabPhone.AVCC, setup.copyOfRange(setup.size - LabPhone.AVCC.size, setup.size))

        // A key frame, then a delta 33 ms later: Annex B, in order, marked.
        screen.frame(byteArrayOf(0x65, 1, 2, 3), 0)
        val key = page.next(Wire.VIDEO_FRAME)!!.first
        assertEquals(Wire.FLAG_KEYFRAME.toInt(), key[2].toInt() and 1)
        assertArrayEquals(byteArrayOf(0, 0, 0, 1, 0x65, 1, 2, 3), key.copyOfRange(11, key.size))
        Thread.sleep(33)
        screen.frame(byteArrayOf(0x41, 9), 33)
        val delta = page.next(Wire.VIDEO_FRAME)!!.first
        assertEquals("no key frame, no pause, nothing held back", 0, delta[2].toInt())

        // The phone sends nothing for 400 ms by its own clock: its own pause. Then a frame it made in time comes late.
        Thread.sleep(400)
        screen.frame(byteArrayOf(0x41, 10), 433)
        assertEquals(Wire.FLAG_AFTER_PAUSE.toInt(), page.next(Wire.VIDEO_FRAME)!!.first[2].toInt())
        Thread.sleep(400)
        screen.frame(byteArrayOf(0x41, 11), 466)
        assertEquals(0, page.next(Wire.VIDEO_FRAME)!!.first[2].toInt())

        // A finger in the middle of the picture, and up again.
        page.say("""{"type":"touch","contacts":[{"id":1,"x":0.5,"y":0.25,"down":true}]}""")
        assertEquals(Triple(true, 592, 230), touch(phone.event("hidSendReport")!!.body["hidReport"] as ByteArray))
        page.say("""{"type":"touch","contacts":[{"id":1,"x":0.5,"y":0.25,"down":false}]}""")
        assertEquals(Triple(false, 592, 230), touch(phone.event("hidSendReport")!!.body["hidReport"] as ByteArray))

        // The page asks for a key frame, and day and night reach the phone.
        page.say("""{"type":"keyframe"}""")
        assertNotNull(phone.event("forceKeyFrame"))
        page.say("""{"type":"night","night":true}""")
        assertEquals(true, (phone.event("setNightMode")!!.body["params"] as Map<*, *>)["nightMode"])
    }

    /**
     * The way in over Bluetooth, twice: the box invites the phone, says who it is, proves it, hands over its Wi-Fi and
     * the address of its AirPlay, and does the first two again over the tunnel, after which CarPlay is live.
     */
    @Test fun anInvitationOverBluetoothBringsThePhoneToTheScreen() {
        val bluetooth = LabIap2.Bridge(dir).also { open.add(it) }
        start(config.copy(wireless = true, wifiSsid = "LAB-WIFI", wifiPassphrase = "lab-passphrase", wifiChannel = 149,
            bluetoothBridge = bluetooth.path, bluetoothDeviceAddress = "02:00:00:00:00:0A"))
        val keys = LabPhone.Keys()
        val overBluetooth = ArrayList<Double>()
        val overTunnel = ArrayList<Double>()
        for (round in 1..2) {
            val invited = bluetooth.invitation().also { open.add(it) }
            val identification = invited.accept()
            assertEquals("the Wi-Fi in the identification", "LAB-WIFI\u0000", String(identification.body().require(24).payload.copyOfRange(10, 19)))
            val (wifi, start) = invited.handoff()
            assertEquals("LAB-WIFI\u0000", String(wifi.require(1).payload))
            assertEquals("lab-passphrase\u0000", String(wifi.require(2).payload))
            assertEquals("the AirPlay port in the start message", airPlayPort, start.require(2).payload.fold(0) { value, byte -> (value shl 8) or (byte.toInt() and 0xff) })

            val phone = phone(keys)
            val page = page()
            connect(phone, pair = round == 1)
            val tunnel = phone.tunnel()
            tunnel.accept()
            assertNotNull(page.says("\"sessionActive\":true"))
            overBluetooth += invited.answered.values
            overTunnel += tunnel.answered.values
            // Another size: the session ends and the box sends its next invitation by itself.
            if (round == 1) assertEquals(200, post("/api/display", """{"width":1184,"height":920,"fps":30,"uiScale":85,"realWidthMm":205}""").statusCode())
            else assertEquals(246L, widthMm(phone.info()))
        }
        // Ten answers a connection, one after the other. Each waited 100 ms for the link's read to time out.
        assertEquals(12, overBluetooth.size)
        assertEquals(8, overTunnel.size)
        for (answers in listOf(overBluetooth, overTunnel)) {
            val typical = answers.sorted()[answers.size / 2]
            assertTrue("the box answers at once, not after $typical ms", typical < 60)
        }
    }

    @Test fun aPageThatVanishesMidPressLiftsTheFingerWhereItWas() {
        start()
        val page = page()
        val phone = phone()
        connect(phone)
        page.says("\"sessionActive\":true")
        page.say("""{"type":"touch","contacts":[{"id":1,"x":0.1,"y":0.2,"down":true}]}""")
        assertEquals(true, touch(phone.event("hidSendReport")!!.body["hidReport"] as ByteArray).first)
        page.close()
        assertEquals(Triple(false, 118, 184), touch(phone.event("hidSendReport")!!.body["hidReport"] as ByteArray))
    }

    @Test fun anotherSizeEndsTheSessionAndThePhoneComesBackToIt() {
        start()
        val page = page()
        val keys = LabPhone.Keys()
        val phone = phone(keys)
        connect(phone)
        assertEquals(205L, widthMm(phone.info()))
        val answer = post("/api/display", """{"width":1184,"height":920,"fps":30,"uiScale":85,"realWidthMm":205,"reason":"manual"}""")
        assertEquals("""{"ok":true}""", answer.body())
        assertTrue("the session ends for the new size", phone.closedByReceiver())
        assertNotNull("the page keeps its picture", page.says("\"restarting\":true"))

        // The same phone again: known, so it verifies without pairing, and reads the new size.
        val back = phone(keys)
        connect(back, pair = false)
        assertEquals(246L, widthMm(back.info()))
        // A receiver started again on this state directory still knows the phone and keeps the size.
        val again = CarPlayServer(ServerConfig.fromArgs(arrayOf(), ConfigStore(config.stateDir).load()!!.toServerDefaults(config.identityDir, config.stateDir))
            .copy(bindAddress = "127.0.0.1", airPlayPort = ServerSocket(0, 1, loopback).use { it.localPort }))
        open.add(again)
        again.start()
        assertEquals(85, again.display.uiScale)
        LabPhone(loopback, again.config.airPlayPort, keys).use { it.pairVerify(); assertEquals(246L, widthMm(it.info())) }
    }

    @Test fun oneMessageCannotFillTheBoxsMemory() {
        start()
        val page = page()
        assertNotNull(page.says("\"hello\""))
        page.say("""{"type":"stats","pad":"${"x".repeat(32 * 1024)}"}""")
        page.say("""{"type":"ping"}""")
        assertNotNull("a long report is fine", page.says("\"pong\""))
        runCatching { page.say("x".repeat(4 * 1024 * 1024)) }
        assertTrue("the page that sends 4 MB in one message is closed", page.gone.await(5, TimeUnit.SECONDS))
        assertNotNull("others are served as before", page().says("\"hello\""))
    }

    @Test fun strangersGetNeitherTheTokenNorTheChannel() {
        start()
        Files.writeString(dir.resolve(WebHub.ACCESS_FILE), """{"token":"$TOKEN","settingsPort":18080}""")
        fun status(path: String, vararg headers: String) = HttpClient.newHttpClient().send(HttpRequest.newBuilder(URI("http://127.0.0.1:$httpPort$path"))
            .apply { if (headers.isNotEmpty()) headers(*headers) }.build(), HttpResponse.BodyHandlers.ofString()).statusCode()
        assertEquals(200, status("/${WebHub.ACCESS_FILE}"))
        assertEquals(403, status("/${WebHub.ACCESS_FILE}", "Sec-Fetch-Site", "cross-site"))
        assertEquals(403, status("/${WebHub.ACCESS_FILE}", "Origin", "https://example.com"))
        assertEquals(403, post("/api/display", "{}", token = "0".repeat(32)).statusCode())
        // A phone that never paired cannot start a session.
        val stranger = phone(LabPhone.Keys().also { it.receiver = ByteArray(32) })
        assertTrue(runCatching { stranger.pairVerify() }.isFailure)
        assertEquals(470, stranger.request("RECORD", "rtsp://lab/1").status)
    }

    private fun post(path: String, body: String, token: String = TOKEN): HttpResponse<String> = HttpClient.newHttpClient().send(
        HttpRequest.newBuilder(URI("http://127.0.0.1:$httpPort$path?token=$token")).POST(HttpRequest.BodyPublishers.ofString(body)).build(),
        HttpResponse.BodyHandlers.ofString())

    private fun widthMm(info: Map<String, Any?>) = ((info["displays"] as List<*>).first() as Map<*, *>)["widthPhysical"]

    private companion object { const val TOKEN = "0123456789abcdef0123456789abcdef" }
}
