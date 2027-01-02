package com.playport.server

import com.shilapi.xcertplay.airplay.AirPlayIcon
import com.shilapi.xcertplay.airplay.AirPlayConfig
import com.shilapi.xcertplay.airplay.AirPlayContact
import com.shilapi.xcertplay.airplay.AirPlayDeviceInfo
import com.shilapi.xcertplay.airplay.AirPlayDisplayConfig
import com.shilapi.xcertplay.airplay.AirPlayViewArea
import com.shilapi.xcertplay.airplay.AirPlayKnobState
import com.shilapi.xcertplay.airplay.AirPlayMediaHandler
import com.shilapi.xcertplay.airplay.AirPlaySession
import com.shilapi.xcertplay.airplay.AirPlaySessionListener
import com.shilapi.xcertplay.airplay.CarPlayMediaEngine
import com.shilapi.xcertplay.airplay.PairingStore
import com.shilapi.xcertplay.mfi.MfiAuthenticator
import com.shilapi.xcertplay.transport.BlockingDuplexByteStream
import com.shilapi.xcertplay.transport.Iap2WirelessCarPlayEndpoint
import com.shilapi.xcertplay.transport.Iap2WirelessControlClient
import com.shilapi.xcertplay.transport.Iap2WirelessControlTerminal
import com.shilapi.xcertplay.transport.Iap2IdentificationConfig
import com.shilapi.xcertplay.mfi.Iap2MfiAuthenticationClient
import com.shilapi.xcertplay.iap2.session.Iap2Session
import java.io.Closeable
import java.net.InetAddress
import java.net.InetSocketAddress
import java.net.NetworkInterface
import java.net.ServerSocket
import java.net.Socket
import java.nio.file.Files
import java.nio.file.Path
import java.util.Properties
import java.util.concurrent.atomic.AtomicBoolean
import org.slf4j.LoggerFactory

/**
 * The desktop CarPlay receiver: RTSP listener, mDNS advertisement, media bridge to browsers and
 * (optionally) the wireless Bluetooth bootstrap.
 */
/** What the supervisor does about a wireless session nobody watches (CarPlayServer.idleAction). */
enum class IdleAction { NONE, RELEASE, WAIT, RESUME }

/**
 * Supervisor-owned idle clock: every accepted connection gets a full grace period, including authentication
 * (DashPlay 2026.10.29 `playport-idle-new-session-grace`). Before, one `viewerSeenAt` counted from boot: a first
 * pairing that took longer than the wait, or a replacement phone, inherited the previous phone's idle time and was
 * released at once, with no page having had a chance to open.
 */
internal class IdleReleaseTimer(startedAt: Long, private val releaseMs: Long) {
    private var viewerSeenAt = startedAt
    private var parked = false
    private var observedSession: Any? = null

    fun action(now: Long, viewerPresent: Boolean, session: Any?): IdleAction {
        if (session != null && session !== observedSession) {
            // Startup or the previous phone's idle time must not cut off a new pairing/authentication.
            viewerSeenAt = now
            parked = false
        }
        observedSession = session
        if (viewerPresent) viewerSeenAt = now
        val action = CarPlayServer.idleAction(now, viewerSeenAt, session != null, parked, releaseMs)
        if (action == IdleAction.RELEASE) parked = true
        if (action == IdleAction.RESUME) parked = false
        return action
    }
}

class CarPlayServer(
    val config: ServerConfig,
    private val configStore: ConfigStore? = null,
    /** What the box's launcher says through the environment (run-receiver.py); a test says it itself. */
    private val env: Map<String, String> = System.getenv(),
    /** Between two looks of the supervisor, and from one invitation to the next at the least. */
    private val lookMs: Long = SUPERVISOR_INTERVAL_MS,
    private val callPauseMs: Long = CALL_PAUSE_MS,
    /** The identity files are there and cannot be used: no wireless CarPlay, and the page says why. */
    private val identityUnusable: Boolean = false,
    private val isThisBox: (String) -> Boolean = ::fromThisBox,
    /** The access point's stations (`iw dev AP station dump`), or null when they cannot be read. */
    private val stations: (String) -> String? = { StationWatch.stationDump(it) },
    /** How long an iPhone has to have been off the box's Wi-Fi for its return to be one (ReturnWatch). */
    awayMs: Long = ReturnWatch.AWAY_MS,
) : Closeable {
    private val log = LoggerFactory.getLogger("playport")

    val identity = AirPlayIdentityStore.loadOrCreate(config.stateDir)
    val deviceId: String = AirPlayIdentityStore.deviceId(identity)
    // Use one adapter identity for Bluetooth bootstrap and AirPlay /info.
    val hostBluetoothMac: String by lazy {
        if (config.wireless) {
            BluetoothBridge.resolvePath(config.bluetoothBridge)?.let(BluetoothBridge::localAddress) ?: deviceId
        } else deviceId
    }
    val bindAddress: InetAddress = Networks.resolve(config.bindAddress)

    val display = DisplayState(
        config.displayWidth,
        config.displayHeight,
        config.displayFps,
        config.uiScale,
        config.hevc,
        config.displayAreas.takeIf { DisplayState.validateAreas(config.displayWidth, config.displayHeight, it, config.displayArea) == null }
            ?: emptyList(),
        config.displayArea,
        config.displayRealWidthMm,
    )
    val hub = WebHub(config, display)
    /** The car browser's position for the iPhone (docs/LOCATION.md); the switch is the page's, kept in config.json. */
    val carLocation = CarLocation(config.carLocation, CarLocation.Datum.of(config.carLocationDatum), log = { log.info(it) })
    val bridge = WebBridge(hub)
    val media = CarPlayMediaEngine(bridge, audioCaptureDirectory = null)

    private val pairings = loadPairings()
    val mfi: MfiAuthenticator by lazy { MfiIdentity.load(config) }

    @Volatile private var activeSession: AirPlaySession? = null
    @Volatile private var serverSocket: ServerSocket? = null
    @Volatile private var advertiser: ServiceAdvertiser? = null
    @Volatile private var wireless: WirelessBootstrap? = null
    @Volatile private var lastBootstrapAt = System.nanoTime() / 1_000_000
    private val closed = AtomicBoolean(false)
    private var wirelessGeneration = 0L
    private val presenceHelper = env["CARPLAY_PRESENCE_HELPER"]
    /** The box has a phone helper: it says whom to invite. */
    val asksPresence: Boolean get() = presenceHelper != null
    @Volatile private var sessionEnded = false
    private val closingForDisplay = AtomicBoolean(false)
    @Volatile private var bootInvite = false
    private var bootDeadline = 0L
    @Volatile private var presenceLearned = false
    @Volatile private var lastPeer: String? = null
    /** One invitation for the owner of a session that dropped by itself (1.4.1, WirelessSessionRecovery). */
    private val sessionRecovery = WirelessSessionRecovery()
    /** The box's access point, once the supervisor has named it. */
    private val accessPoint = StationWatch.fromEnvironment(env)
    /** Whether that owner is still on the box's Wi-Fi while its session looks alive (StationWatch). */
    private val stationWatch = StationWatch(accessPoint, stations = stations)
    /** Whether an iPhone has come back to the box's Wi-Fi while CarPlay is let go for want of a page (ReturnWatch). */
    private val returnWatch = ReturnWatch(awayMs, everyMs = lookMs * 3)

    /** Whom to invite while somebody waits at a page, and what the page is told meanwhile (review 2026-12-27). */
    private val round = CallRound()
    private val files = BoxFiles.fromEnvironment(env)
    /** What pages asked for since the supervisor looked last: true for a tap, false for a page that opened or came back. */
    private val wishes = java.util.concurrent.LinkedBlockingQueue<Boolean>(8)
    /** The iPhone the running invitation, or the last one, is for, and why each one's last came to nothing (BoxNote.why). */
    @Volatile private var calledPhone: String? = null
    private val whys = java.util.concurrent.ConcurrentHashMap<String, String>()
    private val notRecognized = java.util.concurrent.ConcurrentHashMap<String, Int>()
    private var bootCalls = 0
    /** CarPlay ended on the box's own page (BoxFiles.Release): nobody is invited meanwhile. */
    @Volatile private var release: BoxFiles.Release? = null
    private var releaseSeen: String? = null
    private var releasedAt = 0L

    /** duckAudio / unduckAudio commands seen, for the log. */
    private val ducks = java.util.concurrent.atomic.AtomicLong(0)
    private val unducks = java.util.concurrent.atomic.AtomicLong(0)

    @Volatile private var selectedPhone: String? = null
    @Volatile private var invitedPhone: String? = null
    @Volatile private var invitedAt = 0L
    @Volatile private var handoffAcceptedAt = Long.MIN_VALUE / 2
    @Volatile private var handoffRetried = false
    /** When an invitation's Bluetooth link or a session was last closed: the next invitation keeps its distance from
     *  that (restartGap). */
    @Volatile private var closedAt = Long.MIN_VALUE / 2
    /** Until when, and how many more times, a failed invitation is repeated at once (after a display change). */
    @Volatile private var quickRetryUntil = Long.MIN_VALUE / 2
    @Volatile private var quickRetriesLeft = 0

    /** The invited iPhone accepted the Bluetooth bootstrap and is about to join the Wi-Fi. */
    fun handoffAccepted() {
        handoffAcceptedAt = System.nanoTime() / 1_000_000
        calledPhone?.let { notRecognized.remove(it); if (whys[it] != "wifi") whys.remove(it) }
        tell()
    }

    /** An invitation to [phone] is on its way. */
    fun invitationSent(phone: String) {
        calledPhone = phone
        tell()
    }

    /** The invitation to [phone] ended without a yes; [reason] is the bridge's word for it (bridge_reasons.py). */
    fun invitationFailed(phone: String, reason: String?) {
        val why = when (reason) {
            "page-timeout", "timeout" -> "absent"
            // The page says "delete it and add it again" after two in a row, as the box's own page does (pairing_lost).
            "pairing-lost", "auth-failed" -> if (notRecognized.merge(phone, 1, Int::plus)!! >= 2) "unpaired" else "refused"
            "not-paired" -> "unpaired"
            // The box's own Bluetooth, or an invitation called off: nothing about the iPhone.
            "powered-off", "no-adapter", "bluez-gone", "busy", "aborted", null -> return
            else -> "refused"
        }
        if (why != "unpaired" && reason != "pairing-lost" && reason != "auth-failed") notRecognized.remove(phone)
        whys[phone] = why
        tell()
    }

    /** Tells the pages what the box knows about the wait (BoxNote). Sent on only when it changed. */
    private fun tell() {
        val now = System.nanoTime() / 1_000_000
        val phones = if (asksPresence) files.phones() else null
        val waiting = config.wireless && !hub.live
        val calling = wireless?.running == true || round.on(now) || (bootInvite && now < bootDeadline) || files.granted(now) != null
        val step = when {
            !waiting || release != null -> null
            activeSession != null || joiningAfterHandoff(now, handoffAcceptedAt) -> "joining"
            calling && !phones.isNullOrEmpty() -> "calling"
            else -> null
        }
        // While one is being called the note is about that one. Afterwards it names the one that needs something done;
        // when several were simply not there, none.
        val about = if (step != null) calledPhone
            else listOf("unpaired", "wifi", "refused").firstNotNullOfOrNull { why -> whys.entries.firstOrNull { it.value == why }?.key }
                ?: whys.keys.singleOrNull()
        val status = files.status()
        hub.setBoxNote(status.copy(
            lacks = if (identityUnusable) "identity-unusable" else status.lacks,
            phones = phones?.size,
            step = step,
            phone = phones?.firstOrNull { it.address == about }?.name?.takeIf { waiting },
            why = if (!waiting || release != null) null else about?.let { whys[it] } ?: "absent".takeIf { step == null && whys.size > 1 },
            ended = release != null && release?.untilMs == null,
        ))
    }

    /**
     * The invitation [link] failed. Right after a display change the phone is there and its Bluetooth link from the
     * session just closed was still going down (br-connection-canceled): invite it again at once. The supervisor's
     * next round took the reconnect from ~3 s to 11-13 s (XPeng, 2026-10-13: 3 of 9 display changes).
     */
    fun bootstrapFailed(link: WirelessBootstrap) {
        val generation: Long
        synchronized(this) {
            if (closed.get() || link !== wireless || activeSession != null ||
                !quickRetry(System.nanoTime() / 1_000_000, quickRetryUntil, quickRetriesLeft)) return
            quickRetriesLeft--
            generation = wirelessGeneration
        }
        log.info("invitation failed right after the display change; inviting again in {} ms", QUICK_RETRY_DELAY_MS)
        Thread({
            Thread.sleep(QUICK_RETRY_DELAY_MS)
            synchronized(this@CarPlayServer) {
                if (closed.get() || activeSession != null || generation != wirelessGeneration) return@Thread
                restartWireless(confirmedPresent = true)
            }
        }, "wireless-quick-retry").apply { isDaemon = true; start() }
    }

    /** The owner chose the datum in the page (an untouched one follows the default, "auto" since 1.5.0). */
    @Volatile private var datumPicked = config.carLocationDatumPicked

    private fun persisted(): PersistentConfig =
        PersistentConfig.of(config, display, carLocation.enabled, carLocation.datum.id, datumPicked)

    /**
     * The page's "car location" switch. On: the iPhone learns that this accessory gives location only when it
     * identifies the accessory, so a running CarPlay session reconnects (as for a new display, ~5 s). Off: nothing more
     * is sent from now on; the declaration goes with the next connection, without cutting this one. Returns whether
     * CarPlay is reconnecting.
     */
    fun setCarLocation(enabled: Boolean, datum: CarLocation.Datum? = null): Boolean {
        val changed = enabled != carLocation.enabled
        datum?.let { carLocation.datum = it; datumPicked = true }
        carLocation.setSwitch(enabled)
        configStore?.save(persisted())
        log.info("car location switched {}{} datum={}", if (enabled) "on" else "off", if (changed) "" else " (unchanged)",
            carLocation.datum.id)
        if (!enabled || !changed || activeSession == null) return false
        synchronized(this) {
            if (activeSession == null) return false
            sessionRecovery.cancel()
            closingForDisplay.set(true)
            activeSession?.close()
            armQuickRetry()
            restartWireless(confirmedPresent = true)
        }
        return true
    }

    private fun armQuickRetry() {
        quickRetryUntil = System.nanoTime() / 1_000_000 + QUICK_RETRY_WINDOW_MS
        quickRetriesLeft = QUICK_RETRIES
    }

    fun wirelessPhone(): String? = if (presenceHelper == null) config.bluetoothDeviceAddress else selectedPhone

    /** "No phone in use", noted beside a new invitation (onSessionEnded). Whatever is asked next waits for it: written
     *  after the new session's own note it would take the phone in use off the settings page. */
    @Volatile private var idleNote: Thread? = null

    private fun presenceResult(command: String, vararg args: String): String? {
        val helper = presenceHelper ?: return null
        idleNote?.takeIf { it !== Thread.currentThread() }?.join(6_000)
        return runCatching {
            val process = ProcessBuilder(listOf("/usr/bin/python3", helper, command) + args)
                .redirectError(ProcessBuilder.Redirect.DISCARD).apply { environment().putAll(env) }.start()
            // BlueZ lookups slow down while a phone is being bootstrapped; give the helper room.
            if (!process.waitFor(6, java.util.concurrent.TimeUnit.SECONDS)) {
                process.destroyForcibly()
                null
            } else if (process.exitValue() == 0) process.inputStream.bufferedReader().readText().trim() else null
        }.getOrNull()
    }

    private fun presence(command: String, vararg args: String): Boolean = presenceResult(command, *args) != null
    private fun selectedPresent(): Boolean = selectedPhone?.let { presence("present", it) } == true
    private fun selectPhone(): String? = presenceResult("select")?.takeIf { it.matches(Regex("(?:[0-9A-F]{2}:){5}[0-9A-F]{2}")) }

    /**
     * Each phone's iOS major version by its Bluetooth address (SETUP deviceID), kept in phone-ios.properties for its
     * next connection: /info is answered before the phone states its version, and day/night works differently on iOS
     * 26 (setNightMode) and 27 (appearance updates). A phone not seen yet is taken for iOS 27 or newer. Design from
     * the dashplay-tesla fork of DashPlay (GPL-3.0), re-implemented.
     */
    private val iosFile: Path get() = config.stateDir.resolve("phone-ios.properties")
    private fun knownIos(phone: String?): Int? = phone?.takeIf { it.isNotBlank() }?.let { address ->
        runCatching { Properties().apply { Files.newInputStream(iosFile).use { load(it) } }.getProperty(address.uppercase())?.toIntOrNull() }.getOrNull()
    }
    private fun rememberIos(phone: String, version: String) {
        val major = iosMajorVersion(version) ?: return
        if (phone.isBlank() || knownIos(phone) == major) return
        runCatching {
            val all = Properties()
            runCatching { Files.newInputStream(iosFile).use { all.load(it) } }
            all.setProperty(phone.uppercase(), major.toString())
            Files.createDirectories(config.stateDir)
            val temporary = iosFile.resolveSibling("${iosFile.fileName}.tmp")
            Files.newOutputStream(temporary).use { all.store(it, "iPhone iOS major versions by Bluetooth address") }
            Files.move(temporary, iosFile, java.nio.file.StandardCopyOption.REPLACE_EXISTING, java.nio.file.StandardCopyOption.ATOMIC_MOVE)
        }.onFailure { log.warn("phone iOS version not saved: {}", it.message) }
        log.info("phone {} runs iOS {}; appearance updates={}", phone, major, major >= APPEARANCE_MIN_IOS)
    }
    private fun appearanceUpdatesFor(phone: String?): Boolean = appearanceUpdatesForMajor(knownIos(phone))

    val airPlayConfig: AirPlayConfig
        get() = AirPlayConfig(
            deviceName = config.deviceName,
            deviceId = deviceId,
            btMac = hostBluetoothMac,
            sourceVersion = config.sourceVersion,
            // The size setting is the physical width (DisplayState.physicalWidthMm), no longer a larger canvas.
            main = AirPlayDisplayConfig(
                widthPixels = display.width,
                heightPixels = display.height,
                fps = display.fps,
                viewAreas = display.areas.takeIf { it.size > 1 }?.map { AirPlayViewArea(it.width, it.height) },
                initialViewArea = display.area,
                widthPhysicalMm = display.physicalWidthMm(),
            ),
            rightHandDrive = config.rightHandDrive,
            port = config.airPlayPort,
            entertainmentSampleRate = 48_000,
            hevc = display.hevc,
            manufacturer = config.manufacturer,
            model = config.model,
            // The icon opens the CarPlay page's panel, so it carries the panel's name: the product's own, short enough
            // that CarPlay does not cut it (after 1.6.0; 1.6.0 "AutoPlay 设置", before it "盒子设置").
            oemLabel = "AutoPlay",
            icons = listOf(AirPlayIcon(180, 180, checkNotNull(javaClass.getResourceAsStream("/autoplay-icon.png")).use { it.readBytes() })),
            appearanceUpdates = appearanceUpdatesFor(selectedPhone),
            // No audioFormats/audioLatencies and no audio feature bits (1.3.0, always): the iPhone sets up no audio
            // stream and plays everything itself or on the Tesla's Bluetooth (docs/AUDIO.md, ADR-16).
            disableAudioOutput = true,
        )

    private val listener = object : AirPlaySessionListener {
        override fun onSessionActive(session: AirPlaySession) {
            // Since the invitation was accepted the iPhone has joined the Wi-Fi and set the session up. A phone that
            // came back by itself was not invited.
            val now = System.nanoTime() / 1_000_000
            log.info("CarPlay session active peer={} ({}set up in {} s)", session.host,
                if (now - handoffAcceptedAt < HANDOFF_ADMIT_MS) "joined ${StepTimes.seconds(session.startedAtMillis - handoffAcceptedAt)} s after accepting, " else "",
                StepTimes.seconds(now - session.startedAtMillis))
            activeSession = session
            if (presenceHelper != null) sessionRecovery.active(selectedPhone)
            round.end()
            whys.clear()
            notRecognized.clear()
            bootInvite = false
            invitedPhone = null
            handoffAcceptedAt = Long.MIN_VALUE / 2
            handoffRetried = false
            quickRetriesLeft = 0
            lastPeer = session.host
            presenceLearned = false
            stationWatch.watch(session.host)
            hub.setSessionState(true, null)
            tell()
        }

        override fun onSessionEnded(session: AirPlaySession) {
            log.info("CarPlay session ended peer={}", session.host)
            if (activeSession !== session) return
            activeSession = null
            closedAt = System.nanoTime() / 1_000_000
            stationWatch.watch(null)
            // A session the receiver closed itself to apply a new display is already being re-invited;
            // flagging it as ended made the supervisor start a second invitation that cut off the first
            // (fullscreen switch took 19 s instead of ~12 s, 2026-10-11).
            val forDisplay = closingForDisplay.getAndSet(false)
            sessionEnded = !forDisplay
            // The helper takes ~0.3 s on the box, and a new display waited for it (drive of 2026-12-20: 1.05 s from the
            // change to the invitation). The invitation that follows it asks the helper nothing, so it need not wait.
            if (presenceHelper != null) {
                if (forDisplay) Thread({ presence("idle") }, "presence-idle").apply { isDaemon = true }.also { idleNote = it }.start()
                else presence("idle")
            }
            // Dropped by itself, not closed by the box: its owner may be invited once (WirelessSessionRecovery). The
            // box's own closes (idle release, display, location, shutdown) cancel the recovery before they close.
            if (!forDisplay && !closed.get()) sessionRecovery.ended(System.nanoTime() / 1_000_000) else sessionRecovery.cancel()
            // Ended by itself (the phone left, the car slept): the next session can take up a change that waited.
            if (!forDisplay && display.applyPending()) {
                configStore?.save(persisted())
                log.info("display changed to {}x{} @{}fps codec={} for the next session (it waited for this one to end)",
                    display.width, display.height, display.fps, if (display.hevc) "h265" else "h264")
            }
            hub.setSessionState(false, null, restarting = forDisplay)
            tell()
        }

        override fun onDeviceInfo(session: AirPlaySession, info: AirPlayDeviceInfo) {
            log.info("iPhone connected name={} model={} deviceId={} ios={}", info.name, info.model, info.deviceId, info.osVersion.ifEmpty { "-" })
            rememberIos(info.deviceId, info.osVersion)
            hub.setSessionState(true, info.name)
        }

        override fun onHostUiRequested(session: AirPlaySession) {
            if (activeSession !== session) return
            log.info("CarPlay requested receiver settings")
            hub.hostUiRequested()
        }

        override fun onTransportError(message: String) {
            log.warn("AirPlay transport error: {}", message)
        }

        override fun onCommand(session: AirPlaySession, type: String, params: Map<String, Any?>) {
            log.debug("AirPlay command type={} params={}", type, params.keys.sorted().joinToString(","))
            if (type == "modesChanged") {
                val resources = (params["resources"] as? List<*>)?.take(8)?.mapNotNull { entry ->
                    val resource = entry as? Map<*, *> ?: return@mapNotNull null
                    listOf("resourceID", "entity", "owner", "borrower").mapNotNull { key ->
                        (resource[key] as? Number)?.let { "$key=${it.toLong()}" }
                    }.joinToString(",")
                }
                log.info("CarPlay resource ownership: {}", resources)
                // 1.6.10: the call, Siri and navigation states of the same command (CarPlayModes).
                CarPlayModes.appStates(params)?.let { log.info("CarPlay app states: {}", it) }
            }
            // duckAudio / unduckAudio (media_performance_audit #2): the iPhone wants the music under a prompt or Siri
            // lower, then back. The page plays both when music goes through it (after Siri; any car-music-off setup),
            // so it gets the level and the ramp. The volume comes as dB (<= 0) or as a linear fraction (0..1]; both
            // are mapped to a gain. Counted and logged so a drive log shows what the phone really sends.
            if (type == "duckAudio" || type == "unduckAudio") {
                val raw = (params["volume"] as? Number)?.toDouble()
                val level = when {
                    type == "unduckAudio" -> 1.0
                    raw == null -> DUCK_DEFAULT_LEVEL
                    raw <= 0.0 -> Math.pow(10.0, raw / 20.0)
                    raw <= 1.0 -> raw
                    else -> DUCK_DEFAULT_LEVEL
                }.coerceIn(0.0, 1.0)
                val durationMs = ((params["durationMs"] as? Number)?.toLong() ?: 0L).coerceIn(0L, 5_000L)
                val count = (if (type == "duckAudio") ducks else unducks).incrementAndGet()
                log.info("audio {} level={} ms={} volume={} count={}", type, String.format(java.util.Locale.ROOT, "%.3f", level), durationMs, raw ?: "-", count)
                hub.duck(level, durationMs)
            }
        }

        override fun onDebugLog(message: String) {
            log.debug(message)
        }

        override val wantsTraces: Boolean get() = log.isDebugEnabled
    }

    fun start() {
        hub.inputHandler = ::routeInput
        hub.onApplyDisplay = ::applyDisplay
        hub.onInvite = { tapped -> wishes.offer(tapped) }
        hub.onLocation = { carLocation.update(it) }
        hub.onSetLocation = { enabled, datum -> setCarLocation(enabled, datum?.let { CarLocation.Datum.of(it) }) }
        hub.carLocationState = { carLocation.enabled to carLocation.datum.id }
        hub.onViewerJoined = { streamType ->
            if (bridge.hasRecoveryHandler) {
                log.info("requesting keyframe for stream {}", streamType)
                bridge.requestKeyFrame(streamType)
            }
        }
        awaitBindAddress()
        selectedPhone = presenceResult("boot")?.takeIf { it.isNotBlank() }
        bootInvite = selectedPhone != null
        if (!bootInvite && presenceHelper != null) selectedPhone = selectPhone()
        bootDeadline = System.nanoTime() / 1_000_000 + BOOTSTRAP_STALE_MS
        endAsked(System.nanoTime() / 1_000_000)   // ended on the box's page, and the receiver started again meanwhile
        startAirPlayListener()
        // The handoff hands the iPhone this address directly, and it accepts the Bluetooth invitation
        // ~5 s later, so mDNS (5.3 s to announce on the S805) need not delay the invitation. Without
        // wireless CarPlay nothing looks for the AirPlay service.
        if (config.wireless) Thread({
            runCatching { Advertisers.create(config.mdns, airPlayConfig, identity, bindAddress)?.also { it.start() } }
                .onSuccess { if (closed.get()) runCatching { it?.close() } else advertiser = it }
                .onFailure { log.warn("mDNS advertisement failed: {}", it.message) }
        }, "mdns-start").apply { isDaemon = true; start() }
        if (config.wireless && release == null && (presenceHelper == null || bootInvite || selectedPresent())) {
            bootCalls++
            wireless = WirelessBootstrap(this).also { it.start() }
        }
        runCatching { tell() }   // the page is served from here on: the first greeting already says what the box waits for
        startSupervisor()
    }

    /**
     * A receiver started before its network is up (CARPLAY_BIND_WAIT_MS, with ip_nonlocal_bind) loads
     * while the box joins the Wi-Fi, then waits here until the address is really configured, so the
     * presence check and the first invitation see the network. Gives up after the limit.
     */
    private fun awaitBindAddress() {
        val limit = env["CARPLAY_BIND_WAIT_MS"]?.toLongOrNull() ?: return
        val deadline = System.nanoTime() / 1_000_000 + limit
        while (runCatching { java.net.NetworkInterface.getByInetAddress(bindAddress) }.getOrNull() == null) {
            if (System.nanoTime() / 1_000_000 >= deadline || closed.get()) {
                log.warn("bind address {} still not configured; continuing", bindAddress.hostAddress)
                return
            }
            Thread.sleep(100)
        }
        log.info("bind address {} configured", bindAddress.hostAddress)
    }

    private fun startAirPlayListener() {
        val server = ServerSocket()
        server.reuseAddress = true
        server.bind(InetSocketAddress(bindAddress, config.airPlayPort))
        serverSocket = server
        Thread({ acceptLoop(server) }, "airplay-accept").apply {
            isDaemon = true
            start()
        }
        log.info("AirPlay RTSP listening on {}:{}", bindAddress.hostAddress, config.airPlayPort)
    }

    private fun acceptLoop(server: ServerSocket) {
        while (!closed.get() && !server.isClosed) {
            val socket: Socket = try {
                server.accept()
            } catch (error: Exception) {
                if (closed.get() || server.isClosed) return
                log.warn("AirPlay accept failed: {}", error.message)
                // Out of file descriptors, say: accept() then fails at once, every time, and filled the log.
                Thread.sleep(ACCEPT_RETRY_MS)
                continue
            }
            try {
                if (presenceHelper != null) {
                    // The launcher's wait for this port (Launcher.awaitAirPlay), once at every start. The helper was asked
                    // about it as about an iPhone, 1.6 s of address requests that nobody answers, and during the first
                    // minute it was given a session of its own (review 2026-12-22).
                    if (isThisBox(socket.inetAddress.hostAddress)) {
                        socket.close()
                        continue
                    }
                    if (held(System.nanoTime() / 1_000_000)) {
                        log.info("CarPlay was ended on the box's page; rejecting AirPlay connection from {}", socket.remoteSocketAddress)
                        socket.close()
                        continue
                    }
                    val incomingPhone = presenceResult("admit", socket.inetAddress.hostAddress)
                    val current = activeSession
                    // The box's page gave the turn to another iPhone (接入 CarPlay): the one that had it does not come
                    // back in between.
                    val granted = files.granted(System.nanoTime() / 1_000_000)
                    if (current == null && granted != null && incomingPhone != null && incomingPhone != granted) {
                        log.info("another iPhone was given the turn; rejecting AirPlay connection from {}", socket.remoteSocketAddress)
                        socket.close()
                        continue
                    }
                    if (current != null) {
                        // A second phone must never replace an active or negotiating session. The
                        // owner returning after a Wi-Fi drop replaces its own stale session instead.
                        if (incomingPhone == null || incomingPhone != selectedPhone) {
                            log.info("receiver busy; rejecting additional AirPlay connection from {}", socket.remoteSocketAddress)
                            socket.close()
                            continue
                        }
                        log.info("current phone reconnected; replacing its stale session")
                        runCatching { current.close() }
                    }
                    val handoff = System.nanoTime() / 1_000_000 - handoffAcceptedAt < HANDOFF_ADMIT_MS
                    if (incomingPhone != null) selectedPhone = incomingPhone
                    else if (handoff) {
                        // A phone that just joined may not answer ARP yet (2026-10-11: rejected twice ~2 s
                        // after accepting the handoff). The phone we invited is the one arriving now;
                        // AirPlay pair-verify still authenticates it and "remember" binds its identity.
                        log.info("admitting {} as the invited phone after its accepted handoff", socket.remoteSocketAddress)
                    } else if (!bootInvite) {
                        log.info("unknown network peer outside first-pairing window; rejecting AirPlay connection from {}", socket.remoteSocketAddress)
                        socket.close()
                        continue
                    }
                }
                socket.tcpNoDelay = true
                socket.keepAlive = true
                socket.setSoLinger(true, 0)
                log.info("AirPlay connection accepted from {}", socket.remoteSocketAddress)
                val session = AirPlaySession(
                    socket = socket,
                    config = airPlayConfig,
                    identity = identity,
                    pairings = pairings,
                    mfi = mfi,
                    listener = listener,
                    media = media,
                )
                activeSession = session
                session.start()
            } catch (error: Exception) {
                log.warn("AirPlay session bring-up failed: {}", error.message)
                runCatching { socket.close() }
            }
        }
    }

    private var touchDownIds = emptySet<Int>()
    /** The last touch report, so a page that vanished mid-press can be lifted where its fingers were. */
    @Volatile private var lastContacts: List<TouchContactMessage> = emptyList()

    private fun routeInput(message: ClientMessage) {
        val session = activeSession ?: return
        try {
            when (message.type) {
                "touch" -> {
                    val down = message.contacts.filter { it.down }.map { it.id }.toSet()
                    val receivedMs = System.currentTimeMillis()
                    val sent = session.sendTouch(message.contacts.map { AirPlayContact(it.id, it.x, it.y, it.down) })
                    // Only down/up transitions, never positions or every drag packet. Correlate with packet counts.
                    if (down != touchDownIds || !sent) log.info("touch forwarded receivedMs={} epochMs={} down={} sent={}",
                        receivedMs, System.currentTimeMillis(), down.size, sent)
                    touchDownIds = down
                    lastContacts = message.contacts
                }
                // WebHub: the page closed or froze with a finger down. Lift every contact at its last position ((0,0)
                // can cancel an iPhone button tap, input.ts), as the page itself does on pagehide when it can.
                "touch-release" -> if (touchDownIds.isNotEmpty()) {
                    val sent = session.sendTouch(lastContacts.map { AirPlayContact(it.id, it.x, it.y, false) })
                    log.info("touch released for a vanished page contacts={} sent={}", touchDownIds.size, sent)
                    touchDownIds = emptySet()
                }
                "media" -> message.media?.let {
                    // Media keys from the page (1 play, 2 pause, 3 toggle, 4 next, 5 previous): the log then tells a
                    // pause from the car's media card or steering wheel apart from one made on the CarPlay screen.
                    log.info("viewer media key {}", it)
                    session.sendMedia(it)
                }
                "knob" -> message.knob?.let {
                    session.sendKnob(
                        AirPlayKnobState(
                            select = it.select,
                            home = it.home,
                            back = it.back,
                            x = it.x,
                            y = it.y,
                            wheel = it.wheel,
                        ),
                    )
                }
                "siri" -> session.invokeSiri()
                "telephony" -> message.telephony?.let(session::sendTelephony)
                "night" -> message.night?.let(session::setNightMode)
            }
        } catch (error: Exception) {
            log.warn("Input routing failed type={}: {}", message.type, error.message)
        }
    }

    /**
     * Drains the iAP2 file transfers (album artwork) the iPhone starts on the tunneled link. Nothing shows them any
     * more (the Tesla's own media card does, over the car's Bluetooth), but an undrained queue of 256 transfers ends
     * the whole tunneled iAP2 link (Iap2LinkChannel: "received-file queue limit exceeded"), so every packet is taken
     * off the link's queue by the receiver, which never expects a transfer: a SETUP waits in its own small queue and
     * is answered CANCEL when that fills (4) or after its 15 s deadline (expire); data for an unknown transfer is
     * answered CANCEL at once.
     */
    private fun artworkDrain(channel: Iap2Session, name: String, current: () -> Boolean) {
        val artwork = com.shilapi.xcertplay.iap2.message.Iap2ArtworkReceiver(
            send = { channel.sendFileTransfer(it) { current() } },
            complete = { _, _, _ -> false },
            clock = { System.nanoTime() / 1_000_000 },
            onDiagnostic = { log.debug(it) },
        )
        Thread({
            try {
                while (current() && !channel.isClosed) {
                    channel.recvFileTransfer(250)?.let(artwork::receive)
                    artwork.expire()
                }
            } catch (_: Exception) { log.debug("Artwork transport ended") }
        }, "$name-artwork").apply { isDaemon = true; start() }
    }

    fun handleWirelessTunnel(
        stream: BlockingDuplexByteStream,
        identification: Iap2IdentificationConfig,
        endpoint: Iap2WirelessCarPlayEndpoint,
    ): Boolean {
        // Location is declared on this long-lived link only, never on the short Bluetooth one: iOS can bind it to
        // the endpoint that declared it and refuse it on Wi-Fi once RFCOMM closes (DiPlay PR #157).
        val withLocation = carLocation.enabled
        val tunnelIdentification = identification.copy(locationInformationEnabled = withLocation)
        log.info("wireless iAP2 tunnel accepted carLocation={}", withLocation)
        val channel = try {
            Iap2Session.openTunnel(stream, traceContext = "wireless-tunnel", onTrace = if (log.isDebugEnabled) log::debug else null)
        } catch (error: Exception) {
            log.warn("could not open tunneled iAP2 link: {}", error.message)
            return false
        }
        val tunnelSession = activeSession
        val tunnelDone = java.util.concurrent.atomic.AtomicBoolean(false)
        artworkDrain(channel, "wireless") { !tunnelDone.get() && activeSession === tunnelSession }
        Thread(
            {
                try {
                    val result = Iap2WirelessControlClient(
                        session = channel,
                        mfi = Iap2MfiAuthenticationClient(mfi),
                    ).run(
                        identification = tunnelIdentification,
                        endpoint = endpoint,
                        timeoutMillis = Iap2WirelessControlClient.NO_TIMEOUT_MILLIS,
                        locationProvider = carLocation.takeIf { withLocation },
                        onReady = { log.info("wireless iAP2 tunnel ready; CarPlay is live") },
                        onProgress = { log.debug("iAP tunnel $it") },
                    )
                    when (result.terminal) {
                        Iap2WirelessControlTerminal.TIMED_OUT -> log.info("tunneled iAP2 control timed out")
                        Iap2WirelessControlTerminal.CHANNEL_CLOSED -> log.info("tunneled iAP2 channel closed")
                    }
                } catch (error: Exception) {
                    log.warn("tunneled iAP2 control failed: {}", error.message)
                } finally { tunnelDone.set(true) }
            },
            "wireless-tunnel-control",
        ).apply {
            isDaemon = true
            start()
        }
        return true
    }

    private var absentChecks = 0
    private lateinit var idleTimer: IdleReleaseTimer
    private var releaseMs = IDLE_RELEASE_MS

    /** Looks after the connection every [lookMs], and at once when a page asks for an iPhone. After the boot attempt only
     *  a fresh Wi-Fi presence proof permits an invitation, or somebody waiting at a page (CallRound). */
    private fun startSupervisor() {
        releaseMs = env["CARPLAY_IDLE_RELEASE_SECONDS"]?.toLongOrNull()?.coerceAtLeast(0)?.times(1000) ?: IDLE_RELEASE_MS
        if (config.wireless && releaseMs == 0L) log.info("idle release off: CarPlay stays connected without a viewer")
        // The boot invitation has the full wait for a page; so does every connection accepted later (IdleReleaseTimer).
        idleTimer = IdleReleaseTimer(System.nanoTime() / 1_000_000, releaseMs)
        Thread({
            while (!closed.get()) {
                try {
                    var wish = wishes.poll(lookMs, java.util.concurrent.TimeUnit.MILLISECONDS)
                    while (true) wish = (wishes.poll() ?: break) || wish == true
                    if (closed.get()) return@Thread
                    if (config.wireless) look(System.nanoTime() / 1_000_000, wish)
                    tell()
                } catch (interrupted: InterruptedException) {
                    Thread.currentThread().interrupt()
                    return@Thread
                } catch (error: Exception) {
                    log.warn("connection supervisor error: {}", error.message)
                }
            }
        }, "carplay-supervisor").apply { isDaemon = true; start() }
    }

    /** One look at the connection. [wish]: a page asked for an iPhone since the last one (true: somebody tapped). */
    private fun look(now: Long, wish: Boolean?) {
        endAsked(now)
        // Learn the phone's Wi-Fi identity before an idle release can end its session: a phone invited
        // right after pairing, with no page open, was released first and then never invited again,
        // being unknown on this Wi-Fi (F50, 2026-10-19).
        if (activeSession != null && !presenceLearned) lastPeer?.let { peer ->
            selectedPhone?.let { phone ->
                presenceLearned = presence("remember", peer, phone, activeSession?.controllerId.orEmpty())
            }
        }
        if (wish != null) somebodyWaits(now, wish)
        when (idleTimer.action(now, hub.viewerCount > 0, activeSession)) {
            IdleAction.RELEASE -> {
                sessionRecovery.cancel()
                returnWatch.reset()
                log.info("no viewer for {} s: CarPlay released until a page opens or the iPhone comes back", releaseMs / 1000)
                dropWireless()
                runCatching { activeSession?.close() }
                return
            }
            IdleAction.WAIT -> {
                callBack(now)
                return
            }
            IdleAction.RESUME -> {
                returnWatch.reset()
                if (!round.on(now)) {   // the page's own round does it, below
                    log.info("a viewer opened the page: inviting the iPhone again")
                    restartWireless()
                    return
                }
            }
            IdleAction.NONE -> {}
        }
        if (activeSession != null) {
            lastBootstrapAt = now
            absentChecks = 0
            if (stationWatch.gone()) {
                // Left the Wi-Fi: end the session now rather than when its keepalive gives up (~12 s
                // more), so that the one invitation back (WirelessSessionRecovery) goes out at once.
                log.info("the iPhone (Wi-Fi ..{}) left the access point {} checks ago: ending its session",
                    stationWatch.address?.takeLast(5), StationWatch.MISSES)
                runCatching { activeSession?.close() }
            }
            return
        }
        if (presenceHelper == null) {
            // Preserve the legacy policy on receivers that did not opt in.
            if (wireless?.running != true && now - lastBootstrapAt >= 20_000) restartWireless()
            return
        }
        if (now >= bootDeadline) bootInvite = false
        if (held(now)) return
        if (joiningAfterHandoff(now, handoffAcceptedAt)) return
        if (handoffStalled(now, handoffAcceptedAt) && !handoffRetried) {
            // First time on a hotspot, an iPhone joined the Wi-Fi after accepting but never
            // opened AirPlay; one more invitation started CarPlay at once (2026-10-11). The
            // phone's address on this network is not learned yet, so skip the presence check.
            // The page says that it did not join: twice in the drive records its Wi-Fi was off (2026-12-20).
            handoffRetried = true
            selectedPhone?.let { whys[it] = "wifi" }
            log.info("invited phone accepted the handoff but did not connect; inviting it once more")
            restartWireless(confirmedPresent = true)
            return
        }
        if (round.on(now)) {
            callNext(now)
            return
        }
        if (bootInvite) {
            if (wireless?.running != true && now - lastBootstrapAt >= callPauseMs) {
                bootCalls++
                restartWireless()
            }
            return
        }
        if (recoverWirelessSession(now)) return
        invitedPhone?.takeIf { now - invitedAt >= DECLINE_AFTER_MS }?.let { phone ->
            // An online phone that ignores invitations must not block the next person.
            invitedPhone = null
            presence("decline", phone)
            log.info("invited phone did not start CarPlay; backing off before inviting it again")
        }
        val candidate = selectPhone()
        val present = candidate != null
        if (!present) {
            absentChecks++
            // A single missed ARP must not cancel an in-flight Bluetooth handshake.
            if (absentChecks < 3 || now - lastBootstrapAt < 15_000) return
            if (dropWireless()) log.info("phone absent from receiver Wi-Fi; waiting without invitations")
            return
        }
        absentChecks = 0
        val changed = candidate != selectedPhone
        if (!changed && !shouldRestartWireless(activeSession != null, wireless?.running == true,
                now - lastBootstrapAt, present, sessionEnded)) return
        if (activeSession != null) return
        selectedPhone = candidate
        log.info("eligible paired phone selected; restoring CarPlay")
        restartWireless(confirmedPresent = true)
    }

    /**
     * CarPlay is let go for want of a page, and an iPhone that had gone is on the box's Wi-Fi again (ReturnWatch):
     * somebody is getting in. It is called once, so that CarPlay is there when the page opens. Whether it takes the
     * call or not, nothing more is sent until a page asks or it has gone and come back again; a session that comes of
     * it has the usual wait for a page (IdleReleaseTimer) and is released like any other.
     */
    private fun callBack(now: Long) {
        if (presenceHelper == null || release != null || activeSession != null) {
            returnWatch.reset()
            return
        }
        if (wireless?.running == true) return
        val back = returnWatch.back(now) {
            val ap = runCatching(accessPoint).getOrNull()?.takeIf { it.matches(ACCESS_POINT) } ?: return@back null
            val phones = files.wifiAddresses().ifEmpty { return@back null }
            val dump = stations(ap) ?: return@back null
            phones.any { StationWatch.listed(dump, it) }
        }
        if (!back) return
        // The helper has the last word: it knows each iPhone by the address it answers from, and whom to leave alone.
        val phone = selectPhone() ?: return
        if (closed.get() || activeSession != null || release != null) return
        returnWatch.called()
        selectedPhone = phone
        log.info("an iPhone is back on the box's Wi-Fi after {} min away: inviting it ahead of the page", returnWatch.awayMinutes)
        restartWireless(confirmedPresent = true)
        invitedPhone = null   // not one that can be "declined": one call, and nobody waits for it
    }

    /** Calls off the invitation, one about to go out as well; whether one was under way. */
    private fun dropWireless(): Boolean = synchronized(this) {
        ++wirelessGeneration
        val link = wireless ?: return false
        wireless = null
        link.close()
        closedAt = System.nanoTime() / 1_000_000
        true
    }

    /** Somebody opened a page, came back to it or tapped 「连接 iPhone」 on it, and there is no CarPlay: a round of
     *  invitations to every paired iPhone begins (CallRound). */
    private fun somebodyWaits(now: Long, tapped: Boolean) {
        if (presenceHelper == null || activeSession != null) return
        release?.let {
            // Ended on the box's page. While that page is at work (an iPhone being added) it says itself when it is over;
            // ended by the owner, CarPlay comes back when asked for, or for whoever opens a page much later.
            if (it.untilMs != null || (!tapped && now - releasedAt < ENDED_FOR_MS)) return
            release = null
        }
        if (!round.on(now)) {
            whys.clear()
            handoffRetried = false
            log.info("a page {} for CarPlay: inviting the paired iPhones in turn", if (tapped) "asks" else "waits")
        }
        // The last one used has just been called after the start; that counts.
        val last = selectedPhone.takeIf { bootInvite && now < bootDeadline }
        round.begin(now, if (last == null) emptyMap() else mapOf(last to bootCalls.coerceAtMost(2)))
    }

    /** The round's next invitation, once the one before it is over. The first goes out at once; before each one after it
     *  the box looks whether an iPhone is on its Wi-Fi, which takes the helper a second or two. */
    private fun callNext(now: Long) {
        val granted = files.granted(now)
        if (granted == null || granted == selectedPhone) {
            if (now - lastBootstrapAt < callPauseMs) return
            if (wireless?.running == true && now - lastBootstrapAt < CALL_LIMIT_MS) return
        }
        // Nobody known to be paired: the helper asks Bluetooth, which may just have come up.
        val phones = files.phones()?.map { it.address } ?: emptyList()
        val present = if (granted == null && (phones.isEmpty() || round.begun)) selectPhone() else null
        val phone = granted ?: round.next(phones, present) ?: present ?: return
        if (closed.get() || activeSession != null || release != null) return
        selectedPhone = phone
        restartWireless(confirmedPresent = true)
        invitedPhone = null   // not one that can be "declined": it was not seen on the Wi-Fi first
    }

    /** CarPlay ended on the box's own page, to add or change an iPhone, to upgrade, or because the owner wished it
     *  (release-request.json, settings_page.py). Until 1.8.4 that page answered 「请先断开」, and the only way to do so
     *  was to take the iPhone off the Wi-Fi by hand; after the upgrade it then did not come back by itself (drive of
     *  2026-12-20: the box had to be power-cycled). */
    private fun endAsked(now: Long) {
        val request = files.release()
        if (request == null) {
            release = null
            return
        }
        if (request.id == releaseSeen) return
        releaseSeen = request.id
        if (request.untilMs != null && request.untilMs <= now) return
        log.info("CarPlay ended on the box's page")
        release = request
        releasedAt = now
        bootInvite = false
        round.end()
        whys.clear()
        sessionRecovery.cancel()
        dropWireless()
        runCatching { activeSession?.close() }
    }

    /** Nobody is invited or let in: CarPlay was ended on the box's page and that is not over. An iPhone given the turn
     *  there ends it. */
    private fun held(now: Long): Boolean {
        val until = (release ?: return false).untilMs
        if (files.granted(now) == null && (until == null || now < until)) return true
        release = null
        return false
    }

    /**
     * Applies a new display configuration and restarts CarPlay so the phone re-negotiates the
     * display. Returns null on success or a human-readable error.
     */
    fun applyDisplay(asked: DisplayRequest): DisplayOutcome {
        var request = asked
        if (asked.page.isNotEmpty() && hub.watchedElsewhere(asked.page)) {
            // The picture belongs to another page: what this one works out for itself (its window's shape, a codec its
            // browser cannot decode) is left alone, what its owner picks (size, frame rate) goes to the picture there is.
            if (asked.reason != "manual") return DisplayOutcome(left = true)
            request = asked.copy(width = display.width, height = display.height, hevc = display.hevc, areas = display.areas,
                area = display.area, realWidthMm = display.realWidthMm)
        }
        val (width, height, fps, uiScale, hevc) = request
        DisplayState.validate(width, height, fps)?.let { return DisplayOutcome(it) }
        val areas = request.areas.takeIf { it.size > 1 } ?: emptyList()
        DisplayState.validateAreas(width, height, areas, request.area)?.let { return DisplayOutcome(it) }
        val reason = request.reason.take(16).filter { it.isLetterOrDigit() || it == '-' }.ifEmpty { "-" }
        // Only another of the declared areas (the page's window changed shape): move CarPlay there, no reconnect.
        val session = activeSession
        if (areas.isNotEmpty() && session != null && display.sameStream(width, height, fps, uiScale, hevc, areas, request.realWidthMm)) {
            if (request.area == display.area) return DisplayOutcome()
            display.useArea(request.area)
            configStore?.save(persisted().copy(display = display.forNextStart(), windowWidthMm = display.widthForNextStart()))
            val sent = session.showViewArea(request.area)
            log.info("view area {} ({}x{}) of {}x{} sent={} ({})", request.area, areas[request.area].width,
                areas[request.area].height, width, height, sent, reason)
            return if (sent) DisplayOutcome() else DisplayOutcome("view area not sent")
        }
        if (session == null && display.pending == null && display.sameStream(width, height, fps, uiScale, hevc, areas, request.realWidthMm)) {
            // Between sessions (CarPlay is coming back, perhaps for this very display): the phone reads the area at its
            // next connection; restarting the invitation cut the reconnection in progress (two restarts within 5 s for
            // the same display, F50 2026-10-19).
            if (request.area != display.area) display.useArea(request.area)
            configStore?.save(persisted())
            log.info("display {}x{} area {} kept for the next session ({})", width, height, request.area, reason)
            return DisplayOutcome()
        }
        if (request.defer && session != null) {
            display.defer(request.copy(areas = areas))
            configStore?.save(persisted().copy(display = display.forNextStart(), windowWidthMm = display.widthForNextStart()))
            log.info("display {}x{} @{}fps codec={} waits for the session to end ({})", width, height, fps,
                if (hevc) "h265" else "h264", reason)
            return DisplayOutcome(deferred = true)
        }
        display.update(width, height, fps, uiScale, hevc, areas, request.area, request.realWidthMm)
        configStore?.save(persisted())
        log.info(
            "display changed to {}x{} @{}fps uiScale={} widthMm={} (window {} mm) codec={} ({}) areas={} ({}); restarting CarPlay",
            width, height, fps, display.uiScale, display.physicalWidthMm(), display.realWidthMm ?: "-",
            if (display.hevc) "h265" else "h264", display.orientation,
            areas.joinToString(",") { "${it.width}x${it.height}" }.ifEmpty { "-" }, reason,
        )
        val wasActive = activeSession != null
        sessionRecovery.cancel()
        closingForDisplay.set(wasActive)
        val keepLink = displayKeepLinkMs()
        if (wasActive && keepLink > 0 && wireless?.running == true) {
            // Keep the Bluetooth iAP2 link: the iPhone, still on the Wi-Fi, may reopen AirPlay by itself
            // and learn the new display without paging, authenticating and handing off again (~4 s).
            // If it has not come back in time, invite it the usual way.
            val generation = wirelessGeneration
            activeSession?.close()
            Thread({
                Thread.sleep(keepLink)
                synchronized(this@CarPlayServer) {
                    if (closed.get() || activeSession != null || generation != wirelessGeneration) return@Thread
                    log.info("phone did not reopen CarPlay within {} ms after the display change; inviting it", keepLink)
                    armQuickRetry()
                    restartWireless(confirmedPresent = true)
                }
            }, "display-keep-link").apply { isDaemon = true; start() }
            return DisplayOutcome()
        }
        activeSession?.close()
        // The phone was just using CarPlay, so skip the ~2.4 s presence re-check before re-inviting it.
        if (wasActive) armQuickRetry()
        restartWireless(confirmedPresent = wasActive)
        return DisplayOutcome()
    }

    private fun displayKeepLinkMs(): Long =
        env["CARPLAY_DISPLAY_KEEP_LINK_MS"]?.toLongOrNull()?.coerceIn(0, 20_000) ?: 0L

    /**
     * The one invitation for the owner of a session that dropped by itself (WirelessSessionRecovery), sent over
     * Bluetooth without first seeing the phone on the Wi-Fi: after a drop the iPhone often stays off the box's Wi-Fi
     * until CarPlay invites it. Only while that phone is still the selected one and still paired. It is not an
     * invitation that can be "declined": a phone that has walked away must not then wait out a back-off when it comes
     * back. Runs on the supervisor thread, outside the server lock (the helper may take seconds).
     */
    private fun recoverWirelessSession(now: Long): Boolean {
        if (closed.get() || activeSession != null || presenceHelper == null) return false
        val phone = sessionRecovery.candidate(now) ?: return false
        if (selectedPhone != phone || !presence("allowed", phone)) {
            sessionRecovery.cancel()
            return false
        }
        if (closed.get() || activeSession != null || selectedPhone != phone) return false
        if (!sessionRecovery.take(System.nanoTime() / 1_000_000, phone)) return false
        log.info("wireless session dropped; inviting its iPhone once without waiting to see it on the Wi-Fi")
        restartWireless(confirmedPresent = true)
        invitedPhone = null
        return true
    }

    /** confirmedPresent: the caller has just seen the selected phone on the network (skips a ~2.4 s re-check). */
    @Synchronized
    private fun restartWireless(confirmedPresent: Boolean = false) {
        if (!config.wireless || closed.get() || release != null) return
        val generation = ++wirelessGeneration
        sessionEnded = false
        lastBootstrapAt = System.nanoTime() / 1_000_000
        if (presenceHelper != null && selectedPhone != invitedPhone) {
            invitedPhone = selectedPhone
            invitedAt = lastBootstrapAt
        }
        val current = wireless
        wireless = null
        current?.close()
        // Remembered, so that an invitation which takes this one's place a moment later keeps the distance as well.
        if (current != null) closedAt = lastBootstrapAt
        // The link that was just closed, or a session that is closing, needs a moment to let go of Bluetooth. Until 1.8.5
        // every invitation waited for that, also the first one to a page that opened on a parked box, where nothing had
        // been open for hours (0.76 s of the 4.7 s to the first picture on 2026-12-28).
        val gap = restartGap(activeSession != null, lastBootstrapAt, closedAt)
        Thread(
            {
                if (gap > 0) Thread.sleep(gap)
                synchronized(this@CarPlayServer) {
                    if (closed.get() || generation != wirelessGeneration || activeSession != null) return@Thread
                    if (presenceHelper != null && !bootInvite && !confirmedPresent && !selectedPresent()) return@Thread
                    wireless = WirelessBootstrap(this).also { it.start() }
                }
            },
            "wireless-restart",
        ).apply {
            isDaemon = true
            start()
        }
    }

    fun statusLine(): String = buildString {
        append("device=").append(config.deviceName)
        append(" address=").append(bindAddress.hostAddress)
        append(" airplay=").append(config.airPlayPort)
        append(" http=").append(config.httpPort)
        append(" viewers=").append(if (activeSession != null) "1+session" else "0")
    }

    override fun close() {
        if (!closed.compareAndSet(false, true)) return
        sessionRecovery.cancel()
        // The session first: the phone learns at once that CarPlay is over (it stayed open through the 10 s mDNS
        // goodbye on every stop or restart, F50 2026-10-14).
        runCatching { activeSession?.close() }
        runCatching { wireless?.close() }
        runCatching { advertiser?.close() }
        runCatching { serverSocket?.close() }
    }

    private fun loadPairings(): PairingStore = PairingFileStore(config.stateDir).load()

    companion object {
        internal fun iosMajorVersion(version: String): Int? = version.substringBefore('.').toIntOrNull()
        internal fun appearanceUpdatesForMajor(major: Int?): Boolean = (major ?: APPEARANCE_MIN_IOS) >= APPEARANCE_MIN_IOS

        /**
         * An iPhone that accepted the handoff is joining the Wi-Fi; a first join of an unknown hotspot took
         * longer than the 5 s re-invite delay and was interrupted by a new invitation (2026-10-11).
         */
        internal fun joiningAfterHandoff(now: Long, acceptedAt: Long): Boolean = now - acceptedAt in 0 until HANDOFF_JOIN_MS

        /** Shortly after the join grace: the phone accepted but no session started. */
        internal fun handoffStalled(now: Long, acceptedAt: Long): Boolean =
            now - acceptedAt in HANDOFF_JOIN_MS until HANDOFF_JOIN_MS + HANDOFF_RETRY_WINDOW_MS

        internal fun shouldRestartWireless(active: Boolean, running: Boolean, elapsedMs: Long, present: Boolean, justEnded: Boolean = false): Boolean =
            !active && present && (justEnded || elapsedMs >= (if (running) 15_000L else 5_000L))

        /** How long an invitation waits before it goes out at [now]: [RESTART_GAP_MS] while a session is still [open]
         *  (it is being closed for it), what is left of that since a link or a session was last closed at [closedAt]
         *  (now, for the link this invitation replaces), and nothing when that is long ago. */
        internal fun restartGap(open: Boolean, now: Long, closedAt: Long): Long =
            if (open) RESTART_GAP_MS else (RESTART_GAP_MS - (now - closedAt)).coerceIn(0, RESTART_GAP_MS)

        /** A failed invitation is repeated at once while [now] is before [until] and retries are [left]. */
        internal fun quickRetry(now: Long, until: Long, left: Int): Boolean = left > 0 && now < until

        /** AirPlay pair-setup PIN advertised for first-time connections. */
        const val PAIRING_PIN = "3939"
        /** From this iOS major on, day/night goes through the appearance updates (AirPlayConfig.appearanceUpdates). */
        private const val APPEARANCE_MIN_IOS = 27
        /** Music gain under a prompt when duckAudio names no usable volume (about -14 dB). */
        private const val DUCK_DEFAULT_LEVEL = 0.2
        private const val SUPERVISOR_INTERVAL_MS = 2_000L
        /** From the close of an invitation's Bluetooth link, or of a session, to the next invitation. */
        internal const val RESTART_GAP_MS = 750L
        private val ACCESS_POINT = Regex("[A-Za-z0-9._-]{1,15}")
        /** From one invitation to the next at the least, however quickly the first came to nothing. */
        private const val CALL_PAUSE_MS = 5_000L
        /** An invitation without a yes after this long gives the next iPhone its turn (the bridge gives up on one that
         *  does not answer after 8 s; one that answers and then says nothing would hold the round up). */
        private const val CALL_LIMIT_MS = 30_000L
        /** CarPlay ended by the owner stays ended for a page that merely opens within this time (the way back from the
         *  box's page is one). */
        private const val ENDED_FOR_MS = 600_000L
        private const val QUICK_RETRY_DELAY_MS = 1_500L
        internal const val QUICK_RETRY_WINDOW_MS = 15_000L
        internal const val QUICK_RETRIES = 2
        private const val BOOTSTRAP_STALE_MS = 60_000L
        private const val ACCEPT_RETRY_MS = 500L
        private const val DECLINE_AFTER_MS = 45_000L
        private const val HANDOFF_ADMIT_MS = 30_000L
        private const val HANDOFF_JOIN_MS = 25_000L
        private const val HANDOFF_RETRY_WINDOW_MS = 20_000L

        /** A wireless session nobody watches ends after this; the iPhone kept encoding and sending its screen and
         *  ran hot and slow at home with the F50 on all day (2026-10-13). A real car ends it at switch-off.
         *  CARPLAY_IDLE_RELEASE_SECONDS sets another wait, 0 never releases (the picture at once on a reopened page). */
        const val IDLE_RELEASE_MS = 300_000L

        /** [viewerSeenAt]: when a page last watched (or the box started). Parked: released, no invitations
         *  until a page opens again. */
        fun idleAction(now: Long, viewerSeenAt: Long, session: Boolean, parked: Boolean,
                       releaseMs: Long = IDLE_RELEASE_MS): IdleAction = when {
            parked -> if (viewerSeenAt >= now) IdleAction.RESUME else IdleAction.WAIT
            session && releaseMs > 0 && now - viewerSeenAt >= releaseMs -> IdleAction.RELEASE
            else -> IdleAction.NONE
        }
    }
}

/** Whether [host] (a connection's address) is one of this machine's own: the launcher waits for the AirPlay port by
 *  connecting to it from there at every start (Launcher.awaitAirPlay). */
internal fun fromThisBox(host: String): Boolean = host.isNotBlank() && runCatching {
    val address = InetAddress.getByName(host)   // always a literal here (Socket.inetAddress.hostAddress): no lookup
    address.isLoopbackAddress || address.isAnyLocalAddress || NetworkInterface.getByInetAddress(address) != null
}.getOrDefault(false)
