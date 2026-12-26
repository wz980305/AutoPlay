package com.playport.server

import com.shilapi.xcertplay.airplay.AudioFormat
import com.shilapi.xcertplay.airplay.VideoCodec
import io.ktor.server.application.Application
import io.ktor.server.application.call
import io.ktor.server.application.ApplicationCallPipeline
import io.ktor.util.AttributeKey
import io.ktor.server.application.install
import io.ktor.server.plugins.origin
import io.ktor.server.request.receiveText
import io.ktor.server.request.uri
import io.ktor.server.response.respondText
import io.ktor.server.response.respondFile
import io.ktor.server.routing.get
import io.ktor.server.routing.post
import io.ktor.server.routing.routing
import io.ktor.websocket.CloseReason
import io.ktor.websocket.Frame
import io.ktor.websocket.close
import io.ktor.websocket.readText
import io.ktor.websocket.send
import io.ktor.server.websocket.WebSockets
import io.ktor.server.websocket.webSocket
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.cancel
import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.Json
import java.nio.file.Files
import java.nio.file.Path
import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.atomic.AtomicLong

@Serializable
data class TouchContactMessage(val id: Int, val x: Double, val y: Double, val down: Boolean)

@Serializable
data class KnobMessage(
    val select: Boolean = false,
    val home: Boolean = false,
    val back: Boolean = false,
    val x: Int = 0,
    val y: Int = 0,
    val wheel: Int = 0,
)

@Serializable
data class ClientMessage(
    val type: String,
    val contacts: List<TouchContactMessage> = emptyList(),
    val media: Int? = null,
    val knob: KnobMessage? = null,
    val night: Boolean? = null,
    val telephony: Int? = null,
    /** "stats": the viewer's own playback counters (frames drawn, decode delay, ...), numbers only. */
    val stats: Map<String, Double>? = null,
    /** "ack": the page answering the box's "mark" of the same number at once (see LagGate). */
    val mark: Long? = null,
    /** "location": a fix from the car browser (CarLocation), sent only while the page's switch is on. */
    val location: LocationMessage? = null,
    /** "invite": somebody looks at this page and there is no CarPlay on it; true when they tapped for it (CallRound). */
    val tapped: Boolean = false,
)

/** POST /api/location: the switch, and - only when the owner picks one - the datum of the browser's coordinates
 *  ("auto", "wgs84", "gcj02"). */
@Serializable
data class LocationSwitch(val enabled: Boolean, val datum: String? = null)

@Serializable
data class DisplayRequest(
    val width: Int,
    val height: Int,
    // 30 by default: at 60 the iPhone encodes twice the frames on the cable and ran hot (2026-10-12 drive).
    val fps: Int = 30,
    val uiScale: Int = 100,
    val hevc: Boolean = false,
    /** Shapes the page's window takes (each at the stream's top left), and the one in use now. */
    val areas: List<ViewArea> = emptyList(),
    val area: Int = 0,
    /** A change that can wait for the next session (a sharper picture, another codec): never cut the one running. */
    val defer: Boolean = false,
    /** Who asked, for the log: "manual", "shape", "quality", "codec" ... */
    val reason: String = "",
    /** The window as wide as it is on the screen, in mm (2026-12-15): CarPlay is told this width (DisplayState.physicalWidthMm). */
    val realWidthMm: Int? = null,
    /** Which page asks (the id it connects with), so that a second one cannot take the picture's shape ([WebHub.watchedElsewhere]). */
    val page: String = "",
)

/** What became of a display request: an error, or applied now, or kept until the session ends ([DisplayRequest.defer]),
 *  or left alone because the picture belongs to another page. */
data class DisplayOutcome(val error: String? = null, val deferred: Boolean = false, val left: Boolean = false)

@Serializable
data class ServerMessage(
    val type: String,
    val mark: Long? = null,
    val deviceName: String? = null,
    val sessionActive: Boolean = false,
    val width: Int? = null,
    val height: Int? = null,
    val viewers: Int = 0,
    val message: String? = null,
    /** "session" ended because the receiver applies a new display: the phone comes back at once (keep the picture). */
    val restarting: Boolean? = null,
    /** "duck": the music's gain the iPhone asks for (1.0 = as sent) and the ramp to it, from duckAudio/unduckAudio. */
    val level: Double? = null,
    val ms: Long? = null,
    /** "box" and "hello": what the box knows about the wait for an iPhone, and about itself. */
    val box: BoxNote? = null,
)

internal class WsClient(
    val channel: Channel<Frame>,
) {
    val imageReady = java.util.concurrent.atomic.AtomicBoolean(false)
    /** Picture at most 300 ms behind; 192 kB always fits (a fresh session's first keyframe). */
    val lag = LagGate(300_000_000L, 192_000L)
    val nextMark = AtomicLong(0)
    /** Every byte offered to [channel], what [LagGate] counts against what the page confirmed. */
    val queuedBytes = AtomicLong(0)
    fun offer(frame: Frame) = channel.trySend(frame).also {
        if (it.isSuccess) queuedBytes.addAndGet(frame.data.size.toLong())
    }
    /** A missing delta invalidates every following delta until a keyframe is actually accepted. */
    fun offerVideo(frame: Frame, keyframe: Boolean): Boolean {
        val accepted = offer(frame).isSuccess
        imageReady.set(accepted && (keyframe || imageReady.get()))
        return accepted
    }
    val keyframeRequested = AtomicLong(0)
    val id = nextClientId.incrementAndGet()
    /** When anything last came from the page (it answers a mark every 200 ms while it runs). */
    val lastHeard = AtomicLong(System.nanoTime())
    val since: Long = System.nanoTime()
    /** The page instance (a random id the page picks when it loads), so a reconnect replaces its old link at once. */
    @Volatile var page: String = ""
    /** The page runs on a phone: it looks on, the picture's shape is not its to choose. */
    @Volatile var phone = false
    @Volatile var session: kotlinx.coroutines.CoroutineScope? = null
    /** Silent for 3 s: the browser froze the page (a Tesla away from its browser). Its sound is held back and the
     *  picture waits for a keyframe (LagGate) until it answers again; the link itself is kept (SILENT_VIEWER_MS). */
    fun paused(now: Long = System.nanoTime()) = now - lastHeard.get() > PAUSE_NANOS
    @Volatile var wasPaused = false
    val videoSent = AtomicLong(0)
    val videoDropped = AtomicLong(0)
    /** Picture frames were held back from this page since the last one it got (Wire.FLAG_AFTER_HOLD). */
    @Volatile var heldBack = false
    val bytesSent = AtomicLong(0)
    /** The last touch report from this page had a finger down: lift it if the page vanishes or freezes. */
    @Volatile var touchDown = false

    private companion object {
        val nextClientId = AtomicLong(0)
        // 3 s, not 1.5: a page just opened was once quiet for 1.6 s (2026-10-14), and a slow car's page may be.
        const val PAUSE_NANOS = 3_000_000_000L
    }
}

/** Fan-out hub: browsers connect here and the media bridge pushes CarPlay frames to all of them. */
class WebHub(
    private val config: ServerConfig,
    private val display: DisplayState,
    private val scope: CoroutineScope = CoroutineScope(Dispatchers.Default),
) {
    private val json = Json { ignoreUnknownKeys = true }
    private val clients = ConcurrentHashMap.newKeySet<WsClient>()
    private val codecsByStream = ConcurrentHashMap<Int, VideoCodec>()
    private val configByStream = ConcurrentHashMap<Int, Pair<VideoCodec, ByteArray>>()
    private val audioFormatByStream = ConcurrentHashMap<Int, AudioFormat>()

    @Volatile var inputHandler: ((ClientMessage) -> Unit)? = null

    /** Invoked (once per client) when a browser is ready to receive; used to request a keyframe. */
    @Volatile var onViewerJoined: ((Int) -> Unit)? = null
    /** Pages connected to watch (the supervisor releases CarPlay when there are none for a while). */
    val viewerCount: Int get() = clients.size

    /**
     * Whether the picture belongs to another page than [page] (review 2026-12-27). Every page fits CarPlay to its own
     * window by itself. A phone on the box's Wi-Fi that opened the CarPlay page, for which the box's own page has a
     * button, so took the picture's shape away from the car, which did not ask for it back before its window changed or
     * the page was loaded again. Now the shape is the first page's that is not on a phone, for as long as it is there.
     */
    fun watchedElsewhere(page: String): Boolean {
        val mine = clients.firstOrNull { it.page == page }
        val now = System.nanoTime()
        return clients.any { it.page != page && !it.phone && !it.paused(now) && (mine == null || mine.phone || it.id < mine.id) }
    }

    /** Applies a display change; returns null on success or an error message. */
    @Volatile var onApplyDisplay: ((DisplayRequest) -> DisplayOutcome)? = null

    /** A page without CarPlay that somebody looks at asks for an iPhone ("invite"); true when they tapped for it. */
    @Volatile var onInvite: ((Boolean) -> Unit)? = null

    /** A fix from a page ("location"); CarLocation decides what to do with it. */
    @Volatile var onLocation: ((LocationMessage) -> Unit)? = null
    /** The page's car-location switch and datum; returns whether CarPlay is reconnecting to declare it. */
    @Volatile var onSetLocation: ((Boolean, String?) -> Boolean)? = null
    /** The switch and the datum id, for GET /api/display. */
    @Volatile var carLocationState: () -> Pair<Boolean, String> = { false to "wgs84" }

    @Volatile private var sessionActive = false
    /** CarPlay is up, as the pages were told. */
    val live: Boolean get() = sessionActive

    @Volatile private var phoneName: String? = null

    @Volatile private var boxNote = BoxNote()

    /** What the box knows about the wait ([BoxNote]): each page hears of it when it changes and when it connects. */
    @Synchronized fun setBoxNote(note: BoxNote) {
        if (note == boxNote) return
        boxNote = note
        broadcastJson(ServerMessage(type = "box", sessionActive = sessionActive, viewers = clients.size, box = note))
    }

    /** The receiver is about to stop, for an upgrade or a new start: the page says so instead of 「检查盒子电源」. */
    fun goodbye() = broadcastJson(ServerMessage(type = "bye", viewers = clients.size, box = boxNote))

    fun setVideoCodec(type: Int, codec: VideoCodec) {
        codecsByStream[type] = codec
    }

    fun hostUiRequested() {
        broadcastJson(ServerMessage(type = "host-ui", sessionActive = sessionActive))
    }

    /** The iPhone's duckAudio/unduckAudio: every page ramps its music gain to [level] over [durationMs]. */
    fun duck(level: Double, durationMs: Long) {
        broadcastJson(ServerMessage(type = "duck", level = level, ms = durationMs))
    }

    fun videoCodec(type: Int): VideoCodec? = codecsByStream[type]

    fun setSessionState(active: Boolean, name: String?, restarting: Boolean = false) {
        sessionActive = active
        phoneName = name
        broadcastJson(
            ServerMessage(
                type = "session",
                deviceName = config.deviceName,
                sessionActive = active,
                viewers = clients.size,
                message = name,
                restarting = restarting.takeIf { it },
            ),
        )
    }

    fun broadcastVideoConfig(type: Int, codecData: ByteArray) {
        val codec = codecsByStream[type] ?: VideoCodec.H264
        configByStream[type] = codec to codecData
        val frame = Wire.videoConfig(type, codec, display.width, display.height, codecData)
        broadcastBinary(frame)
    }

    /** [afterPause]: the frame ends a pause the iPhone made itself (1.8.2); every page is told (Wire.FLAG_AFTER_PAUSE). */
    fun broadcastVideoFrame(type: Int, keyframe: Boolean, naluBytes: ByteArray, afterPause: Boolean = false) {
        val frame = Wire.videoFrame(type, keyframe, naluBytes, System.nanoTime() / 1000, afterPause)
        for (client in clients) {
            if (!client.lag.open(System.nanoTime(), client.queuedBytes.get())) {
                // The page is behind: no picture until it catches up, then a fresh keyframe (below).
                client.imageReady.set(false)
                client.videoDropped.incrementAndGet()
                client.heldBack = true
                continue
            }
            if (!keyframe && !client.imageReady.get()) {
                // Every viewer starts decoding at a keyframe; drop deltas until one arrives.
                maybeRequestKeyframe(client, type)
                client.heldBack = true
                continue
            }
            val out = if (client.heldBack) Wire.withFlag(frame, Wire.FLAG_AFTER_HOLD) else frame
            if (client.offerVideo(Frame.Binary(true, out), keyframe)) {
                client.videoSent.incrementAndGet()
                client.bytesSent.addAndGet(out.size.toLong())
                client.heldBack = false
            } else {
                client.videoDropped.incrementAndGet()   // send queue full: this viewer cannot keep up
                client.heldBack = true
            }
        }
    }

    fun broadcastScreenActive(type: Int, active: Boolean) {
        broadcastBinary(Wire.screenActive(type, active))
    }

    fun broadcastAudioConfig(type: Int, format: AudioFormat) {
        audioFormatByStream[type] = format
        broadcastBinary(Wire.audioConfig(type, format))
    }

    fun broadcastAudioPacket(type: Int, timestampUs: Long, payload: ByteArray) {
        val bytes = Wire.audioPacket(type, timestampUs, payload)
        val now = System.nanoTime()
        for (client in clients) {
            if (!client.paused(now)) client.offer(Frame.Binary(true, bytes))   // a frozen page gets no stale sound
        }
    }

    fun broadcastAudioStopped(type: Int) {
        audioFormatByStream.remove(type)
        broadcastBinary(Wire.audioStopped(type))
    }

    private fun broadcastBinary(bytes: ByteArray) {
        for (client in clients) {
            client.offer(Frame.Binary(true, bytes))
        }
    }

    private fun broadcastJson(message: ServerMessage) {
        val text = json.encodeToString(ServerMessage.serializer(), message)
        for (client in clients) {
            client.offer(Frame.Text(text))
        }
    }

    private val recoveringStreams = ConcurrentHashMap.newKeySet<Int>()

    /** The phone command can wait on its event socket. Never hold the viewer's Netty reader/writer behind it.
     * Coalesce recovery per stream so a stalled phone cannot accumulate an unbounded number of workers. */
    private fun requestKeyframe(type: Int) {
        val handler = onViewerJoined ?: return
        if (!recoveringStreams.add(type)) return
        val job = scope.launch(Dispatchers.IO) {
            val started = System.nanoTime()
            try { handler(type) }
            catch (error: Exception) { log.warn("keyframe request failed stream={} kind={}", type, error.javaClass.simpleName) }
            finally { log.info("keyframe request stream={} elapsedMs={}", type, (System.nanoTime() - started) / 1_000_000) }
        }
        job.invokeOnCompletion { recoveringStreams.remove(type) }
    }

    private fun maybeRequestKeyframe(client: WsClient, type: Int) {
        val now = System.nanoTime()
        val last = client.keyframeRequested.get()
        if (now - last > KEYFRAME_REQUEST_INTERVAL_NS && client.keyframeRequested.compareAndSet(last, now)) {
            requestKeyframe(type)
        }
    }

    /** Ktor module: WebSocket endpoint with token auth plus status API. */
    fun install(application: Application, webRoot: Path) {
        // The largest message of the page is its report, some 1.5 kB. Without a limit one message could be as large as the
        // sender liked, held in memory whole.
        application.install(WebSockets) { maxFrameSize = MAX_PAGE_MESSAGE }
        val wsReceived = AttributeKey<Long>("dashplayWsReceived")
        application.intercept(ApplicationCallPipeline.Monitoring) {
            if (call.request.uri.substringBefore('?') == "/ws") call.attributes.put(wsReceived, System.nanoTime())
        }
        application.routing {
            get("/api/status") {
                call.respondText(statusJson(), io.ktor.http.ContentType.Application.Json)
            }
            get("/api/display") {
                call.respondText(displayJson(), io.ktor.http.ContentType.Application.Json)
            }
            post("/api/display") {
                if (call.request.queryParameters["token"] != config.accessToken || !call.fromOwnPage()) {
                    call.respondText(
                        """{"error":"invalid token"}""",
                        io.ktor.http.ContentType.Application.Json,
                        io.ktor.http.HttpStatusCode.Forbidden,
                    )
                    return@post
                }
                val request = try {
                    json.decodeFromString(DisplayRequest.serializer(), call.receiveText())
                } catch (_: Exception) {
                    call.respondText(
                        """{"error":"malformed request"}""",
                        io.ktor.http.ContentType.Application.Json,
                        io.ktor.http.HttpStatusCode.BadRequest,
                    )
                    return@post
                }
                val applier = onApplyDisplay
                if (applier == null) {
                    call.respondText(
                        """{"error":"display control unavailable"}""",
                        io.ktor.http.ContentType.Application.Json,
                        io.ktor.http.HttpStatusCode.ServiceUnavailable,
                    )
                    return@post
                }
                val outcome = applier(request)
                val error = outcome.error
                if (error != null) {
                    call.respondText(
                        "{\"error\":\"$error\"}",
                        io.ktor.http.ContentType.Application.Json,
                        io.ktor.http.HttpStatusCode.BadRequest,
                    )
                    return@post
                }
                call.respondText(if (outcome.deferred) """{"ok":true,"deferred":true}"""
                    else if (outcome.left) """{"ok":true,"left":true}""" else """{"ok":true}""",
                    io.ktor.http.ContentType.Application.Json)
            }
            post("/api/location") {
                if (call.request.queryParameters["token"] != config.accessToken || !call.fromOwnPage()) {
                    call.respondText(
                        """{"error":"invalid token"}""",
                        io.ktor.http.ContentType.Application.Json,
                        io.ktor.http.HttpStatusCode.Forbidden,
                    )
                    return@post
                }
                val request = try {
                    json.decodeFromString(LocationSwitch.serializer(), call.receiveText())
                } catch (_: Exception) {
                    call.respondText(
                        """{"error":"malformed request"}""",
                        io.ktor.http.ContentType.Application.Json,
                        io.ktor.http.HttpStatusCode.BadRequest,
                    )
                    return@post
                }
                val setter = onSetLocation
                if (setter == null) {
                    call.respondText(
                        """{"error":"location unavailable"}""",
                        io.ktor.http.ContentType.Application.Json,
                        io.ktor.http.HttpStatusCode.ServiceUnavailable,
                    )
                    return@post
                }
                val restarting = setter(request.enabled, request.datum)
                call.respondText("""{"ok":true,"enabled":${request.enabled},"restarting":$restarting}""",
                    io.ktor.http.ContentType.Application.Json)
            }
            webSocket("/ws") {
                val token = call.request.queryParameters["token"]
                if (token != config.accessToken || !call.fromOwnPage()) {
                    close(CloseReason(CloseReason.Codes.VIOLATED_POLICY, "invalid token"))
                    return@webSocket
                }
                val upgradedAt = System.nanoTime()
                val upgradeMs = (upgradedAt - (call.attributes.getOrNull(wsReceived) ?: upgradedAt)) / 1_000_000
                val client = WsClient(Channel(capacity = SEND_QUEUE_CAPACITY))
                client.page = call.request.queryParameters["page"]?.take(32)?.filter { it.isLetterOrDigit() } ?: ""
                client.phone = call.request.queryParameters["phone"] == "1"
                client.session = this
                // The same page connecting again (it came back from a freeze): its old link goes at once, not after
                // SILENT_VIEWER_MS, so the two never share the stream.
                if (client.page.isNotEmpty()) clients.filter { it.page == client.page }.forEach { old ->
                    log.info("viewer client={} replaced by client={}", old.id, client.id)
                    old.session?.cancel()
                }
                clients.add(client)
                val from = "${call.request.origin.remoteHost}:${call.request.origin.remotePort}"
                log.info("viewer connected client={} from={} page={}{} viewers={}", client.id, from, client.page,
                    if (client.phone) " (on a phone)" else "", clients.size)
                log.info("viewer upgraded client={} epochMs={} upgradeMs={}", client.id, System.currentTimeMillis(), upgradeMs)
                var ending = "page closed"
                val wsSession = this
                val writer = launch {
                    try {
                        for (frame in client.channel) {
                            wsSession.send(frame)
                        }
                    } catch (_: Exception) {
                        // The reader loop below handles disconnects.
                    }
                }
                val marker = launch {
                    while (true) {
                        delay(MARK_INTERVAL_MS)
                        // A page that stopped answering marks was frozen (a Tesla's reverse gear, 2026-10-14) or lost:
                        // close it, so it holds nothing and the log says when.
                        val silentMs = (System.nanoTime() - client.lastHeard.get()) / 1_000_000
                        if (client.paused() && !client.wasPaused) {
                            client.wasPaused = true
                            log.info("viewer paused client={} (silent {} ms)", client.id, silentMs)
                            releaseTouch(client, "paused")
                        }
                        if (silentMs > SILENT_VIEWER_MS) {
                            ending = "silent ${silentMs} ms"
                            // Cancel, not close(): a close frame waits behind a frozen page's full socket and never
                            // finished (Tesla, 2026-10-14: the frozen viewer stayed listed next to its successor).
                            wsSession.cancel()
                            break
                        }
                        val id = client.nextMark.incrementAndGet()
                        val frame = Frame.Text("""{"type":"mark","mark":$id}""")
                        // Counted with the mark itself, so its answer confirms everything up to here.
                        client.lag.marked(id, System.nanoTime(), client.queuedBytes.get() + frame.data.size)
                        client.offer(frame)
                    }
                }
                try {
                    wsSession.send(
                        Frame.Text(
                            json.encodeToString(
                                ServerMessage.serializer(),
                                ServerMessage(
                                    type = "hello",
                                    deviceName = config.deviceName,
                                    sessionActive = sessionActive,
                                    width = display.width,
                                    height = display.height,
                                    viewers = clients.size,
                                    message = phoneName,
                                    box = boxNote,
                                ),
                            ),
                        ),
                    )
                    // Replay codec/audio setup so a viewer that joins late can decode.
                    configByStream.forEach { (type, value) ->
                        client.offer(
                            Frame.Binary(true, Wire.videoConfig(type, value.first, display.width, display.height, value.second)),
                        )
                    }
                    audioFormatByStream.forEach { (type, format) ->
                        client.offer(Frame.Binary(true, Wire.audioConfig(type, format)))
                    }
                    val readyAt = System.nanoTime()
                    configByStream.keys.forEach { streamType -> requestKeyframe(streamType) }
                    log.info("viewer ready client={} setupMs={} keyframeQueueMs={}", client.id,
                        (System.nanoTime() - upgradedAt) / 1_000_000, (System.nanoTime() - readyAt) / 1_000_000)
                    for (frame in incoming) {
                        val heardAt = System.nanoTime()
                        if (client.wasPaused) {
                            // Back from a freeze on the same link: a fresh keyframe at once.
                            client.wasPaused = false
                            log.info("viewer resumed client={} after {} ms", client.id, (heardAt - client.lastHeard.get()) / 1_000_000)
                            configByStream.keys.forEach { streamType -> requestKeyframe(streamType) }
                        }
                        client.lastHeard.set(heardAt)
                        // Binary frames from a page (the microphone uplink of older builds) carry nothing now.
                        if (frame is Frame.Binary) continue
                        val text = (frame as? Frame.Text)?.readText() ?: continue
                        val message = try {
                            json.decodeFromString(ClientMessage.serializer(), text)
                        } catch (_: Exception) {
                            continue
                        }
                        if (message.type == "ack") {
                            message.mark?.let { client.lag.acked(it, System.nanoTime()) }
                        } else if (message.type == "keyframe") {
                            configByStream.keys.forEach { streamType -> requestKeyframe(streamType) }
                        } else if (message.type == "stats") {
                            log.info(statsLine(client.id, client.videoSent.get(), client.videoDropped.get(),
                                client.bytesSent.get(), message.stats.orEmpty()))
                        } else if (message.type == "ping") {
                            client.offer(Frame.Text("""{"type":"pong"}"""))
                        } else if (message.type == "location") {
                            message.location?.let { onLocation?.invoke(it) }
                        } else if (message.type == "invite") {
                            if (!sessionActive) onInvite?.invoke(message.tapped)
                        } else {
                            if (message.type == "touch") client.touchDown = message.contacts.any { it.down }
                            inputHandler?.invoke(message)
                        }
                    }
                } catch (error: Exception) {
                    if (ending == "page closed") ending = "${error.javaClass.simpleName}: ${error.message}"
                    throw error
                } finally {
                    clients.remove(client)
                    releaseTouch(client, ending)
                    client.channel.close()
                    writer.cancel()
                    marker.cancel()
                    log.info("viewer closed client={} after {} s ({}) viewers={}", client.id,
                        (System.nanoTime() - client.since) / 1_000_000_000, ending, clients.size)
                }
            }
            get("/{path...}") {
                val relative = call.request.uri.substringBefore('?').trimStart('/').ifEmpty { "index.html" }
                val resolved = webRoot.resolve(relative).normalize()
                // Whatever the spelling: /receiver-access.json/ and /x/../receiver-access.json name the same file, and
                // were served to anyone (review 2026-12-04).
                if (resolved == webRoot.resolve(ACCESS_FILE).normalize()) {
                    // The viewer token for pages on this network: only to this box's own page, never cached.
                    val file = webRoot.resolve(ACCESS_FILE)
                    if (!call.fromOwnPage() || !Files.isRegularFile(file)) {
                        call.respondText("{}", io.ktor.http.ContentType.Application.Json, io.ktor.http.HttpStatusCode.Forbidden)
                        return@get
                    }
                    call.response.headers.append("Cross-Origin-Resource-Policy", "same-origin")
                    call.response.headers.append("Cache-Control", "no-store")
                    call.respondText(Files.readString(file), io.ktor.http.ContentType.Application.Json)
                    return@get
                }
                val file = if (resolved.startsWith(webRoot) && Files.isRegularFile(resolved)) resolved else webRoot.resolve("index.html")
                if (!Files.isRegularFile(file)) {
                    call.respondText(
                        "playport: the browser client is not built yet. Run `cd web && npm install && npm run build`, then reload.",
                    )
                    return@get
                }
                // The page and the files beside it keep their names from release to release, so a browser must ask
                // each time (1.6.7): without a word on caching it kept index.html and browser-check.js for hours on
                // its own estimate, and a page that reloads for an upgraded box (web/src/fresh.ts) has to get the new
                // ones. Files under assets/ carry a hash in their names in a release build and may be kept.
                if (!file.startsWith(webRoot.resolve("assets"))) call.response.headers.append("Cache-Control", "no-cache")
                call.respondFile(file.toFile())
            }
        }
    }

    /** A page that left or froze with a finger down (media_performance_audit #16): lift it on the phone, once. */
    private fun releaseTouch(client: WsClient, why: String) {
        if (!client.touchDown) return
        client.touchDown = false
        log.info("viewer client={} {} with a finger down: lifting it", client.id, why)
        inputHandler?.invoke(ClientMessage(type = "touch-release"))
    }

    private fun displayJson(): String = kotlinx.serialization.json.buildJsonObject {
        put("width", kotlinx.serialization.json.JsonPrimitive(display.width))
        put("height", kotlinx.serialization.json.JsonPrimitive(display.height))
        put("fps", kotlinx.serialization.json.JsonPrimitive(display.fps))
        put("uiScale", kotlinx.serialization.json.JsonPrimitive(display.uiScale))
        put("hevc", kotlinx.serialization.json.JsonPrimitive(display.hevc))
        put("areas", kotlinx.serialization.json.buildJsonArray {
            display.areas.forEach { area -> add(kotlinx.serialization.json.buildJsonObject {
                put("width", kotlinx.serialization.json.JsonPrimitive(area.width))
                put("height", kotlinx.serialization.json.JsonPrimitive(area.height))
            }) }
        })
        put("area", kotlinx.serialization.json.JsonPrimitive(display.area))
        // The window's real width the box holds, and the width CarPlay is told (2026-12-15).
        display.realWidthMm?.let { put("realWidthMm", kotlinx.serialization.json.JsonPrimitive(it)) }
        put("widthMm", kotlinx.serialization.json.JsonPrimitive(display.physicalWidthMm()))
        // A change waiting for the session to end (DisplayState.pending): shown as "next connection" in the settings.
        put("pending", kotlinx.serialization.json.JsonPrimitive(display.pending != null))
        put("orientation", kotlinx.serialization.json.JsonPrimitive(display.orientation))
        // The page's car-location switch (CarLocation): the page sends fixes only while it is on.
        val (locationOn, locationDatum) = carLocationState()
        put("carLocation", kotlinx.serialization.json.JsonPrimitive(locationOn))
        put("carLocationDatum", kotlinx.serialization.json.JsonPrimitive(locationDatum))
        put(
            "presets",
            kotlinx.serialization.json.buildJsonArray {
                DisplayState.PRESETS.forEach { preset ->
                    add(
                        kotlinx.serialization.json.buildJsonObject {
                            put("label", kotlinx.serialization.json.JsonPrimitive(preset.label))
                            put("width", kotlinx.serialization.json.JsonPrimitive(preset.width))
                            put("height", kotlinx.serialization.json.JsonPrimitive(preset.height))
                            put("orientation", kotlinx.serialization.json.JsonPrimitive(preset.orientation))
                        },
                    )
                }
            },
        )
    }.toString()

    private fun statusJson(): String = kotlinx.serialization.json.buildJsonObject {
        put("deviceName", kotlinx.serialization.json.JsonPrimitive(config.deviceName))
        put("sessionActive", kotlinx.serialization.json.JsonPrimitive(sessionActive))
        put("phone", phoneName?.let { kotlinx.serialization.json.JsonPrimitive(it) } ?: kotlinx.serialization.json.JsonNull)
        put("viewers", kotlinx.serialization.json.JsonPrimitive(clients.size))
        put(
            "display",
            kotlinx.serialization.json.buildJsonObject {
                put("width", kotlinx.serialization.json.JsonPrimitive(display.width))
                put("height", kotlinx.serialization.json.JsonPrimitive(display.height))
                put("fps", kotlinx.serialization.json.JsonPrimitive(display.fps))
                put("uiScale", kotlinx.serialization.json.JsonPrimitive(display.uiScale))
                put("hevc", kotlinx.serialization.json.JsonPrimitive(display.hevc))
                put("orientation", kotlinx.serialization.json.JsonPrimitive(display.orientation))
            },
        )
    }.toString()

    companion object {
        private val log = org.slf4j.LoggerFactory.getLogger("viewer")

        /** One diagnostics line per viewer report: receiver-side totals, then the viewer's own numbers. */
        internal fun statsLine(id: Long, sent: Long, dropped: Long, bytes: Long, stats: Map<String, Double>): String =
            buildString {
                append("viewer stats client=").append(id)
                append(" sentFrames=").append(sent).append(" droppedFrames=").append(dropped)
                append(" sentKB=").append(bytes / 1024)
                stats.toSortedMap().forEach { (key, value) ->
                    if (key.matches(Regex("[A-Za-z]{1,24}")) && value.isFinite()) {
                        append(' ').append(key).append('=')
                        append(if (value == Math.rint(value)) value.toLong().toString() else String.format(java.util.Locale.ROOT, "%.1f", value))
                    }
                }
            }

        /**
         * Whether a request comes from this box's own page: [origin] (absent on a same-origin GET or outside a browser)
         * must be the address the request went to, [host], and [fetchSite] (Sec-Fetch-Site) must not name another
         * site. Another site could load the viewer token and open the viewer channel (audit 2026-10-13, A2).
         *
         * [listening] is the port this server listens on. Since 1.6.8 the box leads port 443 of its own address
         * here, so the page is opened as https://name/ and its Origin names no port. HTTP/1.1 then has `Host: name`
         * and Ktor answers 443 for it; HTTP/2 has `:authority: name` and Ktor 3.6 answers the listening port
         * instead (HttpMultiplexedConnectionPoint.serverPort), which would refuse the box's own page. So an https
         * Origin on port 443 of the same host is this box's page as well when [host] carries the listening port:
         * whatever answers there is this box (the page, or LuCI when the redirect is not in place).
         */
        internal fun ownPage(origin: String?, host: String?, fetchSite: String?, listening: Int? = null): Boolean {
            if (fetchSite != null && fetchSite != "same-origin" && fetchSite != "none") return false
            if (origin == null) return true
            val uri = runCatching { java.net.URI(origin) }.getOrNull() ?: return false
            val defaultPort = when (uri.scheme) { "https" -> 443; "http" -> 80; else -> return false }
            val wanted = runCatching { java.net.URI("${uri.scheme}://$host") }.getOrNull() ?: return false
            if (uri.host == null || !uri.host.equals(wanted.host, ignoreCase = true)) return false
            val from = if (uri.port == -1) defaultPort else uri.port
            val to = if (wanted.port == -1) defaultPort else wanted.port
            return from == to || (uri.scheme == "https" && from == 443 && listening != null && to == listening)
        }

        // The address the request went to: the Host header (HTTP/1.1) or :authority (HTTP/2, no Host header,
        // so the phone's display request got a 403 on 2026-10-13), from the connection point of either.
        private fun io.ktor.server.application.ApplicationCall.fromOwnPage(): Boolean = ownPage(
            request.headers["Origin"], "${request.local.serverHost}:${request.local.serverPort}",
            request.headers["Sec-Fetch-Site"], request.local.localPort)

        private const val SEND_QUEUE_CAPACITY = 1024
        private const val MAX_PAGE_MESSAGE = 64L * 1024
        /** Written by the box's startup (run-receiver.py): {"token": ..., "settingsPort": ...}. */
        const val ACCESS_FILE = "receiver-access.json"
        private const val KEYFRAME_REQUEST_INTERVAL_NS = 1_000_000_000L
        private const val MARK_INTERVAL_MS = 200L
        /** No answer to marks for this long: the page is gone. A shorter silence only pauses it (WsClient.paused):
         *  a Tesla page back within 10 minutes goes on over the same link. */
        private const val SILENT_VIEWER_MS = 600_000L
    }
}
