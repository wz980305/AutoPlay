package com.playport.server

import com.shilapi.xcertplay.iap2.wire.Iap2CsmFramer
import com.shilapi.xcertplay.iap2.wire.Iap2Frame
import com.shilapi.xcertplay.iap2.wire.Iap2Parameter
import com.shilapi.xcertplay.iap2.wire.Iap2ParameterList
import com.shilapi.xcertplay.transport.Iap2LinkConfig
import com.shilapi.xcertplay.transport.Iap2LinkEngine
import java.io.Closeable
import java.net.InetAddress
import java.net.ServerSocket
import java.nio.file.Files
import java.nio.file.Path
import java.util.concurrent.ConcurrentLinkedQueue
import java.util.concurrent.LinkedBlockingQueue
import java.util.concurrent.TimeUnit

/**
 * The iPhone's side of iAP2 (review 2026-12-22): over Bluetooth, where the box identifies itself, proves it is an
 * accessory and hands over its Wi-Fi, and over the AirPlay tunnel, where the same opens CarPlay for good. [send]
 * carries link bytes to the box; bytes from the box go to [receive].
 */
internal class LabIap2(private val link: Closeable? = null, private val send: (ByteArray) -> Unit) : Closeable {
    private val inbound = LinkedBlockingQueue<ByteArray>()
    private val outbound = ConcurrentLinkedQueue<ByteArray>()
    private val frames = LinkedBlockingQueue<Iap2Frame>()
    @Volatile private var closed = false
    /** How long the box took to answer each request, by the message it answered with (ms). */
    val answered = LinkedHashMap<Int, Double>()

    private val pump = Thread({
        // What this phone asks for: acknowledgements half a second apart, so nothing here depends on their timing.
        val engine = Iap2LinkEngine(Iap2LinkConfig(maxOutgoing = 5, controlSessionVersion = 2))
        val framer = Iap2CsmFramer()
        fun now() = System.nanoTime() / 1_000_000
        engine.start(wiredInitiator = false, nowMillis = now())
        while (!closed && engine.state() != Iap2LinkEngine.State.DEAD) {
            while (engine.writable()) engine.sendControl(outbound.poll() ?: break, now())
            engine.advanceTime(now())
            engine.takeOutput().takeIf { it.isNotEmpty() }?.let(send)
            while (true) {
                val event = engine.pollEvent() ?: break
                if (event is Iap2LinkEngine.Event.Control) frames.addAll(framer.offer(event.bytes))
            }
            inbound.poll(1, TimeUnit.MILLISECONDS)?.let { engine.feed(it, now()) }
        }
    }, "lab-iap2").apply { isDaemon = true }

    fun start() = apply { pump.start() }
    fun receive(bytes: ByteArray) = inbound.put(bytes)

    fun say(id: Int, vararg parameters: Iap2Parameter) { outbound.add(Iap2Frame(id, Iap2ParameterList.of(*parameters).encode()).encodedFrame()) }
    fun hear(id: Int, millis: Long = 5_000): Iap2Frame {
        val deadline = System.nanoTime() + millis * 1_000_000
        while (true) {
            val left = deadline - System.nanoTime()
            val frame = (if (left > 0) frames.poll(left, TimeUnit.NANOSECONDS) else null) ?: error("no ${id.toString(16)} from the box")
            if (frame.messageId == id) return frame
        }
    }

    private fun ask(request: Int, answer: Int, vararg parameters: Iap2Parameter): Iap2Frame {
        val at = System.nanoTime()
        say(request, *parameters)
        return hear(answer).also { answered[answer] = (System.nanoTime() - at) / 1e6 }
    }

    /** Who the box is and that it is an accessory, then its subscriptions: the start of both links. Returns its identification. */
    fun accept(): Iap2Frame {
        val identification = ask(0x1d00, 0x1d01)
        say(0x1d02)
        ask(0xaa00, 0xaa01)
        check(ask(0xaa02, 0xaa03, Iap2Parameter(0, ByteArray(32) { it.toByte() })).body().require(0).payload.size == 64)
        val at = System.nanoTime()
        say(0xaa05)
        hear(0x4154) // StartCallStateUpdates, the last of the box's subscriptions
        answered[0x4154] = (System.nanoTime() - at) / 1e6
        return identification
    }

    /** The Wi-Fi the box hands over (its name and password) and where its AirPlay is. */
    fun handoff(): Pair<Iap2ParameterList, Iap2ParameterList> {
        say(0x4e0d, Iap2Parameter(0, byteArrayOf(1)))
        return ask(0x5702, 0x5703).body() to ask(0x4300, 0x4301).body()
    }

    override fun close() { closed = true; pump.interrupt(); runCatching { link?.close() } }

    /** A bt-bridge that reaches this phone over loopback instead of Bluetooth: the box's command line and pipes stay.
     *  The iPhones named in the file `away` do not answer; `called` lists whom the box called, in order. */
    class Bridge(private val directory: Path) : Closeable {
        private val server = ServerSocket(0, 4, InetAddress.getByName("127.0.0.1"))
        fun away(vararg phones: String) { Files.writeString(directory.resolve("away"), phones.joinToString("\n")) }
        val called: List<String> get() = directory.resolve("called").let { if (Files.exists(it)) Files.readAllLines(it) else emptyList() }
        val path: Path = Files.writeString(directory.resolve("bt-bridge"), """
            |#!/usr/bin/env python3
            |import os, pathlib, socket, sys, threading
            |if '--print-address' in sys.argv:
            |    print('02:00:00:00:00:0C'); sys.exit()
            |here, phone = pathlib.Path(__file__).parent, sys.argv[sys.argv.index('--address') + 1]
            |with open(here / 'called', 'a') as called: called.write(phone + '\n')
            |if (here / 'away').exists() and phone in (here / 'away').read_text().split():
            |    print('bt-bridge: reason=page-timeout', file=sys.stderr); sys.exit(1)
            |link = socket.create_connection(('127.0.0.1', ${server.localPort}))
            |link.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            |print('bt-bridge: RFCOMM connected', file=sys.stderr, flush=True)
            |def up():
            |    while data := os.read(0, 65536): link.sendall(data)
            |    os._exit(0)
            |threading.Thread(target=up, daemon=True).start()
            |while data := link.recv(65536): os.write(1, data)
            |""".trimMargin()).also { it.toFile().setExecutable(true) }

        /** The box's next invitation, as the phone sees it: an iAP2 link that has just opened. */
        fun invitation(millis: Int = 10_000): LabIap2 {
            server.soTimeout = millis
            val link = server.accept().apply { tcpNoDelay = true }
            val phone = LabIap2(link) { link.getOutputStream().run { write(it); flush() } }
            Thread({
                val chunk = ByteArray(8192)
                runCatching { while (true) { val count = link.getInputStream().read(chunk); if (count < 0) break; phone.receive(chunk.copyOf(count)) } }
            }, "lab-bluetooth").apply { isDaemon = true; start() }
            return phone.start()
        }

        override fun close() = server.close()
    }
}
