package com.playport.server

import java.io.ByteArrayOutputStream
import java.io.Closeable
import java.net.URI
import java.net.http.HttpClient
import java.net.http.WebSocket
import java.nio.ByteBuffer
import java.util.concurrent.CompletableFuture
import java.util.concurrent.CompletionStage
import java.util.concurrent.CountDownLatch
import java.util.concurrent.LinkedBlockingQueue
import java.util.concurrent.TimeUnit

/** The car's page as the box sees it: what it was sent, and what it says. It answers the box's marks at once, as main.ts does. */
internal class LabPage(address: URI, client: HttpClient = HttpClient.newHttpClient()) : WebSocket.Listener, Closeable {
    val text = LinkedBlockingQueue<String>()
    private val frames = LinkedBlockingQueue<ByteArray>()
    val gone = CountDownLatch(1)
    private val parts = ByteArrayOutputStream()
    private val words = StringBuilder()
    private var sending: CompletableFuture<*> = CompletableFuture.completedFuture(null)
    private val socket: WebSocket = client.newWebSocketBuilder().buildAsync(address, this).get(20, TimeUnit.SECONDS)

    override fun onOpen(ws: WebSocket) = ws.request(Long.MAX_VALUE)
    override fun onText(ws: WebSocket, data: CharSequence, last: Boolean): CompletionStage<*>? {
        words.append(data)
        if (!last) return null
        val message = words.toString().also { words.clear() }
        val mark = Regex("""\{"type":"mark","mark":(\d+)\}""").matchEntire(message)
        if (mark != null) send(ws, """{"type":"ack","mark":${mark.groupValues[1]}}""") else text.add(message)
        return null
    }
    override fun onBinary(ws: WebSocket, data: ByteBuffer, last: Boolean): CompletionStage<*>? {
        parts.write(ByteArray(data.remaining()).also { data.get(it) })
        if (last) frames.add(parts.toByteArray().also { parts.reset() })
        return null
    }
    override fun onClose(ws: WebSocket, code: Int, reason: String): CompletionStage<*>? { gone.countDown(); return null }
    override fun onError(ws: WebSocket, error: Throwable) = gone.countDown()

    /** One after the other: this client refuses a message while another is on its way. */
    @Synchronized private fun send(ws: WebSocket, json: String) = sending.thenCompose { ws.sendText(json, true) }.also { sending = it }
    fun say(json: String) { send(socket, json).get(5, TimeUnit.SECONDS) }

    /** The next message of [kind] (Wire's first byte), or null within [millis]. */
    fun next(kind: Byte, millis: Long = 3_000): ByteArray? = frames.next(millis) { it[0] == kind }
    /** The next text message with [part] in it, or null within [millis]. */
    fun says(part: String, millis: Long = 3_000): String? = text.next(millis) { part in it }

    private fun <T : Any> LinkedBlockingQueue<T>.next(millis: Long, wanted: (T) -> Boolean): T? {
        val deadline = System.nanoTime() + millis * 1_000_000
        while (true) {
            val left = deadline - System.nanoTime()
            val found = (if (left > 0) poll(left, TimeUnit.NANOSECONDS) else null) ?: return null
            if (wanted(found)) return found
        }
    }

    override fun close() = socket.abort()
}
