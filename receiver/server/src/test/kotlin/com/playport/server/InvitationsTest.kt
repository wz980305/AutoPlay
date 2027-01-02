package com.playport.server

import io.ktor.server.engine.embeddedServer
import io.ktor.server.netty.Netty
import java.io.Closeable
import java.net.InetAddress
import java.net.ServerSocket
import java.net.URI
import java.nio.file.Files
import java.nio.file.Path
import kotlinx.coroutines.runBlocking
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test

/**
 * Whom the box invites and what a waiting page is told (review 2026-12-27), with the receiver as it runs on the box
 * beside a stand-in for its phone helper: two iPhones are paired, Anna used CarPlay last. Until 1.8.4 the box called
 * Anna for a minute after its start and then nobody it did not see on its Wi-Fi, and the page said 「等待 iPhone」.
 */
class InvitationsTest {
    private val anna = "02:00:00:00:00:0A"
    private val ben = "02:00:00:00:00:0B"
    private val loopback = InetAddress.getByName("127.0.0.1")
    private val dir = Files.createTempDirectory("autoplay-invitations")
    private val airPlayPort = ServerSocket(0, 1, loopback).use { it.localPort }
    private val open = ArrayList<Closeable>()
    private var httpPort = 0
    private lateinit var bluetooth: LabIap2.Bridge
    private lateinit var receiver: CarPlayServer

    /** The phone helper's commands, as phone-presence.py answers them, from files the test keeps: who starts (`last`),
     *  who is seen on the Wi-Fi (`present`), who is at the door (`arriving`). `asked` lists the commands. */
    private val helper: Path = Files.writeString(dir.resolve("helper.py"), """
        |import json, pathlib, sys, time
        |here, command = pathlib.Path(__file__).parent, sys.argv[1]
        |with open(here / 'asked', 'a') as asked: asked.write(' '.join(sys.argv[1:]) + '\n')
        |def says(name):
        |    text = (here / name).read_text().strip() if (here / name).exists() else ''
        |    if not text: sys.exit(1)
        |    print(text)
        |grant = json.loads((here / 'pairing-request.json').read_text()) if (here / 'pairing-request.json').exists() else {}
        |if command == 'boot': says('last')
        |elif command == 'select':
        |    if time.monotonic() < grant.get('expires', 0): print(grant['phone'])
        |    else: says('present')
        |elif command == 'admit': says('arriving')
        |elif command == 'remember':
        |    if grant.get('phone') == sys.argv[3]: (here / 'pairing-request.json').unlink()
        |elif command == 'present': sys.exit(0 if (here / 'present').exists() and (here / 'present').read_text().strip() == sys.argv[2] else 1)
        |""".trimMargin())

    @Before fun box() {
        LabIdentity.write(dir.resolve("identity/offline-mfi"))
        bluetooth = LabIap2.Bridge(dir).also { open.add(it) }
        file("last", anna)
        file("phone-presence.json", """{"paired":["$anna","$ben"],"names":{"$anna":"Anna","$ben":"Ben"},"phones":{"$anna":{},"$ben":{}},"last_phone":"$anna"}""")
        file("status.json", """{"identity":{"state":"provided"},"bluetooth":{"state":"on"}}""")
    }

    @After fun stop() {
        open.asReversed().forEach { runCatching { it.close() } }
        dir.toFile().deleteRecursively()
    }

    private fun file(name: String, text: String): Path {
        val part = Files.writeString(dir.resolve("$name.part"), text)
        return Files.move(part, dir.resolve(name), java.nio.file.StandardCopyOption.REPLACE_EXISTING)
    }

    private fun start(wireless: Boolean = true, lookMs: Long = 100, more: Map<String, String> = emptyMap(), awayMs: Long = ReturnWatch.AWAY_MS) {
        val config = ServerConfig(identityDir = dir.resolve("identity"), stateDir = dir.resolve("state"), bindAddress = "127.0.0.1",
            airPlayPort = airPlayPort, accessToken = TOKEN, displayWidth = 1184, displayHeight = 920, displayFps = 30, uiScale = 100,
            mdns = "off", wireless = wireless, wifiSsid = "LAB-WIFI", wifiPassphrase = "lab-passphrase", wifiChannel = 149, bluetoothBridge = bluetooth.path)
        receiver = CarPlayServer(config, null, env = mapOf(
            "CARPLAY_PRESENCE_HELPER" to helper.toString(), "CARPLAY_PRESENCE_STATE" to dir.resolve("phone-presence.json").toString(),
            "CARPLAY_STATUS_FILE" to dir.resolve("status.json").toString(), "CARPLAY_RELEASE_FILE" to dir.resolve("release-request.json").toString()) + more,
            lookMs = lookMs, callPauseMs = 1_000, isThisBox = { false },
            // The access point's stations, as the test lists them.
            stations = { runCatching { Files.readString(dir.resolve("stations")) }.getOrNull() }, awayMs = awayMs).also { open.add(it) }
        val http = embeddedServer(Netty, port = 0, host = "127.0.0.1") { receiver.hub.install(this, dir) }.start(false)
        open.add(Closeable { http.stop(0, 500) })
        httpPort = runBlocking { http.engine.resolvedConnectors().first().port }
        receiver.start()
    }

    private fun page(id: String = "lab", phone: Boolean = false) =
        LabPage(URI("ws://127.0.0.1:$httpPort/ws?token=$TOKEN&page=$id${if (phone) "&phone=1" else ""}")).also { open.add(it) }

    /** The iPhone takes the invitation and brings CarPlay up, as in EndToEndTest. */
    private fun answer(address: String, keys: LabPhone.Keys = LabPhone.Keys(address)): LabPhone {
        val invited = bluetooth.invitation().also { open.add(it) }
        invited.accept()
        invited.handoff()
        file("arriving", address)
        return LabPhone(loopback, airPlayPort, keys).also { phone ->
            open.add(phone)
            phone.info()
            if (keys.receiver == null) phone.pairSetup()
            phone.pairVerify()
            phone.authSetup()
            phone.setup()
            phone.screen()
            phone.record()
        }
    }

    private fun waitFor(what: String, millis: Long = 10_000, true_: () -> Boolean) {
        val deadline = System.nanoTime() + millis * 1_000_000
        while (!true_()) {
            assertTrue(what, System.nanoTime() < deadline)
            Thread.sleep(20)
        }
    }

    private fun letters() = bluetooth.called.joinToString("") { if (it == anna) "A" else "B" }

    @Test fun withoutAPageOnlyTheLastOneUsedIsCalled() {
        bluetooth.away(anna, ben)
        start()
        waitFor("the box calls again and again after its start") { letters().length >= 5 }
        assertEquals("nobody looks: only the last one used", "AAAAA", letters().take(5))
    }

    @Test fun whoeverIsThereIsFoundWhilePageWaits() {
        bluetooth.away(anna)   // Ben drives today
        start()
        waitFor("the box's own calls after its start") { letters().length >= 2 }
        val page = page()
        val hello = page.says("\"hello\"")!!
        assertTrue("two iPhones are known: $hello", "\"phones\":2" in hello)
        page.say("""{"type":"invite"}""")
        val phone = answer(ben)
        assertTrue("Ben got a turn soon: ${letters()}", letters().substringBefore('B').length <= 4)
        assertNotNull("the page hears that Ben is called", page.says("\"phone\":\"Ben\""))
        assertNotNull("and that he is coming", page.says("\"step\":\"joining\""))
        assertNotNull(page.says("\"type\":\"session\",\"deviceName\":\"PlayPort\",\"sessionActive\":true"))
        assertFalse(phone.closedByReceiver(300))
        // CarPlay is up: nobody is called any more.
        val calls = letters()
        Thread.sleep(1_000)
        assertEquals(calls, letters())
    }

    @Test fun thePageSaysWhoCouldNotBeReachedAndATapTriesAgain() {
        bluetooth.away(anna, ben)
        file("phone-presence.json", """{"paired":["$anna"],"names":{"$anna":"Anna"},"phones":{"$anna":{}},"last_phone":"$anna"}""")
        start()
        val page = page()
        page.say("""{"type":"invite"}""")
        val absent = page.says("\"why\":\"absent\"")!!
        assertTrue(absent, "\"phone\":\"Anna\"" in absent && "\"step\":\"calling\"" in absent && "\"phones\":1" in absent)
        bluetooth.away()   // Anna switched her Bluetooth on
        page.say("""{"type":"invite","tapped":true}""")
        answer(anna)
        assertNotNull(page.says("\"sessionActive\":true"))
    }

    @Test fun carPlayEndedOnTheBoxsPageStaysEndedUntilAskedFor() {
        start()
        val page = page()
        val keys = LabPhone.Keys(anna)
        val phone = answer(anna, keys)
        assertNotNull(page.says("\"sessionActive\":true"))
        file("release-request.json", """{"id":"1","until":null}""")
        assertTrue("CarPlay ends", phone.closedByReceiver())
        assertNotNull("the page is told", page.says("\"ended\":true"))
        val calls = letters()
        file("present", anna)   // the phone is still on the box's Wi-Fi: that used to be reason enough to invite it
        page.say("""{"type":"invite"}""")   // the page opened again on the way back from the box's page
        Thread.sleep(1_500)
        assertEquals("nobody is called", calls, letters())
        val uninvited = LabPhone(loopback, airPlayPort, keys).also { open.add(it) }
        assertTrue("nor let in", runCatching { uninvited.info() }.isFailure)
        page.say("""{"type":"invite","tapped":true}""")
        answer(anna, keys)
        assertNotNull(page.says("\"sessionActive\":true"))
    }

    @Test fun anIPhoneThatComesBackIsCalledOnceAheadOfThePage() {
        // 2026-12-28: CarPlay had been let go for want of a page, the iPhone came back to the box's Wi-Fi, and nothing was
        // sent until the page opened 34 s later. Anna's iPhone as the helper has learned it on the Wi-Fi, and the access
        // point's own list of stations.
        val wifi = "02:00:00:00:00:a1"
        file("phone-presence.json", """{"paired":["$anna"],"names":{"$anna":"Anna"},"last_phone":"$anna",
            |"phones":{"$anna":{"networks":{"100.96.0.0/24":{"ip":"100.96.0.150","mac":"${wifi.replace(":", "")}"}}}}}""".trimMargin())
        fun stations(vararg listed: String) = file("stations", listed.joinToString("") { "Station $it (on lab0)\n\tinactive time:\t0 ms\n" })
        stations(wifi)
        start(more = mapOf("CARPLAY_IDLE_RELEASE_SECONDS" to "1", "CARPLAY_AP_INTERFACE" to "lab0"), awayMs = 600)
        val keys = LabPhone.Keys(anna)
        val first = answer(anna, keys)
        assertTrue("nobody looks at a page: CarPlay is let go", first.closedByReceiver(5_000))
        file("present", anna)   // still on the box's Wi-Fi, as the helper would say
        val calls = letters()
        Thread.sleep(1_200)
        assertEquals("the one that was let go is not called back", calls, letters())
        stations()              // the Wi-Fi drops for a moment
        Thread.sleep(250)
        stations(wifi)
        Thread.sleep(1_000)
        assertEquals("nor after a drop of the Wi-Fi", calls, letters())
        stations()              // gone with its owner
        Thread.sleep(1_200)
        stations(wifi)          // and back: somebody is getting in
        val second = answer(anna, keys)
        assertEquals("called once", calls + "A", letters())
        assertFalse("CarPlay is there before any page", second.closedByReceiver(300))
        assertTrue("and is let go again when no page opens", second.closedByReceiver(5_000))
        Thread.sleep(1_200)
        assertEquals("after which it is left alone", calls + "A", letters())
        // It goes and comes back once more and does not take the call (its Bluetooth is off): one call for one return,
        // not one at every look for as long as the helper is asked who is back.
        bluetooth.away(anna)
        stations()
        Thread.sleep(1_200)
        stations(wifi)
        waitFor("called after another absence") { letters().length > calls.length + 1 }
        Thread.sleep(2_500)
        assertEquals("one call, answered or not", calls + "AA", letters())
    }

    @Test fun anotherIPhoneIsGivenTheTurn() {
        start()
        val page = page()
        val annasKeys = LabPhone.Keys(anna)
        val phone = answer(anna, annasKeys)
        assertNotNull(page.says("\"sessionActive\":true"))
        // 「接入 CarPlay」 in Ben's row on the box's page: the grant, and CarPlay ended for it.
        val until = System.nanoTime() / 1e9 + 60
        file("pairing-request.json", """{"phone":"$ben","boot":"${Files.readString(Path.of("/proc/sys/kernel/random/boot_id")).trim()}","expires":$until}""")
        file("release-request.json", """{"id":"2","until":$until}""")
        assertTrue("Anna's CarPlay ends", phone.closedByReceiver())
        file("arriving", anna)
        val back = LabPhone(loopback, airPlayPort, annasKeys).also { open.add(it) }
        assertTrue("Anna's iPhone does not come back in between", runCatching { back.info() }.isFailure)
        answer(ben)
        assertNotNull(page.says("\"sessionActive\":true"))
        assertEquals("AB", letters())
    }

    @Test fun anUpgradeEndsCarPlayAndTheOldRequestDoesNotOutliveIt() {
        // The request holds for a moment; the receiver of the new version finds it expired and invites as after any start.
        file("release-request.json", """{"id":"3","until":${System.nanoTime() / 1e9 - 1}}""")
        start()
        val page = page()
        answer(anna)
        assertNotNull(page.says("\"sessionActive\":true"))
    }

    @Test fun aBoxWithoutIdentityFilesSaysSoOnThePage() {
        file("status.json", """{"identity":{"state":"missing"},"bluetooth":{"state":"on"}}""")
        start(wireless = false, lookMs = 60_000)
        val page = page()
        // In the greeting itself, before the receiver's first look round (the lab, 2026-12-27: a page that was there
        // sooner said 「等待 iPhone」 until then).
        val hello = page.says("\"hello\"")!!
        assertTrue(hello, "\"lacks\":\"identity\"" in hello)
        page.say("""{"type":"invite","tapped":true}""")
        Thread.sleep(500)
        assertEquals("there is nothing to invite with", emptyList<String>(), bluetooth.called)
    }

    @Test fun aSecondPageDoesNotTakeThePicturesShape() {
        start()
        val car = page("car")
        assertNotNull(car.says("\"hello\""))
        val phone = page("hand", phone = true)
        assertNotNull(phone.says("\"hello\""))
        fun shape(page: String, width: Int, height: Int, reason: String = "shape", scale: Int = 100) =
            receiver.applyDisplay(DisplayRequest(width, height, 30, scale, reason = reason, page = page, realWidthMm = 200))
        assertTrue("the car's window decides", !shape("car", 1184, 920).left)
        assertTrue("a phone's does not", shape("hand", 780, 1400).left)
        assertEquals(1184 to 920, receiver.display.width to receiver.display.height)
        shape("hand", 780, 1400, reason = "manual", scale = 115)
        assertEquals("a size picked on the phone goes to the car's picture", Triple(1184, 920, 115),
            Triple(receiver.display.width, receiver.display.height, receiver.display.uiScale))
        val tablet = page("tablet")
        assertNotNull(tablet.says("\"hello\""))
        assertTrue("nor does a page that came later", shape("tablet", 1600, 1200).left)
        car.close()
        waitFor("the car's page is gone") { receiver.hub.viewerCount == 2 }
        assertTrue("then the next one's does", !shape("tablet", 1600, 1200).left)
        assertNull("and an old page, which does not say who it is, is served as before",
            receiver.applyDisplay(DisplayRequest(1184, 920, 30, 100, reason = "shape")).error)
        assertEquals(1184, receiver.display.width)
    }

    @Test fun thePageHearsThatTheReceiverStops() {
        start()
        val page = page()
        assertNotNull(page.says("\"hello\""))
        receiver.hub.goodbye()
        assertNotNull(page.says("\"bye\""))
    }

    private companion object { const val TOKEN = "0123456789abcdef0123456789abcdef" }
}
