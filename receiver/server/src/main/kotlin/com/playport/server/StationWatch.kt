package com.playport.server

import java.io.File
import java.util.concurrent.TimeUnit

/**
 * Notices that the iPhone of a live wireless session has left the box's Wi-Fi (review 2026-12-04).
 *
 * On the road the iPhone sometimes drops off the access point all at once and does not come back by itself
 * (WirelessSessionRecovery). The session only ended when the control connection's keepalive gave up, some 12 s later
 * (F50, 2026-11-29), with a frozen picture in the car until then. Its end is what sends the one quick invitation back,
 * so CarPlayServer ends it as soon as the phone has been missing from the access point's station list for [misses]
 * checks in a row (a check every 2 s).
 *
 * The phone is known by the Wi-Fi address its session's peer has in the ARP table, and is missed only after it has
 * been seen in the station list: when anything cannot be read, the session is left to its keepalive as before. The
 * access point is asked for at each session's start: the receiver is started before the Wi-Fi is up, and the
 * supervisor names the access point once it is ([fromEnvironment]).
 */
internal class StationWatch(
    private val accessPoint: () -> String?,
    private val misses: Int = MISSES,
    private val arp: () -> String? = { runCatching { File("/proc/net/arp").readText() }.getOrNull() },
    private val stations: (String) -> String? = ::stationDump,
) {
    private var ap: String? = null
    private var peer: String? = null
    private var station: String? = null
    private var seen = false
    private var missing = 0

    /** The phone's Wi-Fi address, once known. */
    val address: String? @Synchronized get() = station

    /** A session from [peer] (its IPv4 address on the hotspot) went live; null: none is live. */
    @Synchronized fun watch(peer: String?) {
        this.peer = peer
        ap = if (peer == null) null else runCatching(accessPoint).getOrNull()?.takeIf { it.matches(INTERFACE) }
        station = null
        seen = false
        missing = 0
    }

    /** One check: true once the phone has been missing [misses] times in a row since it was last seen. */
    @Synchronized fun gone(): Boolean {
        val ap = ap ?: return false
        val host = peer ?: return false
        val mac = station ?: lookUp(host)?.also { station = it } ?: return false
        val dump = stations(ap)
        if (dump == null) {   // not read: no evidence either way
            missing = 0
            return false
        }
        if (listed(dump, mac)) {
            seen = true
            missing = 0
            return false
        }
        if (!seen) return false
        missing++
        return missing >= misses
    }

    private fun lookUp(host: String): String? =
        arp()?.lineSequence()?.drop(1)
            ?.map { it.trim().split(WHITESPACE) }
            // IP address, HW type, Flags (0x0: incomplete), HW address, Mask, Device
            ?.firstOrNull { it.size >= 4 && it[0] == host && it[2] != "0x0" }
            ?.get(3)?.lowercase()
            ?.takeIf { it.matches(MAC) && it != "00:00:00:00:00:00" }

    companion object {
        const val MISSES = 3
        private val INTERFACE = Regex("[A-Za-z0-9._-]{1,15}")
        private val WHITESPACE = Regex("\\s+")

        /**
         * The access point from CARPLAY_AP_INTERFACE, or else the file CARPLAY_AP_INTERFACE_FILE names, read when
         * asked (the box's supervisor writes it once the Wi-Fi is up: run-receiver.py).
         */
        fun fromEnvironment(env: Map<String, String> = System.getenv()): () -> String? {
            env["CARPLAY_AP_INTERFACE"]?.trim()?.takeIf { it.isNotEmpty() }?.let { name -> return { name } }
            val file = env["CARPLAY_AP_INTERFACE_FILE"]?.takeIf { it.isNotBlank() } ?: return { null }
            return { runCatching { File(file).readText().trim() }.getOrNull() }
        }
        private val MAC = Regex("[0-9a-f]{2}(?::[0-9a-f]{2}){5}")
        private val STATION = Regex("(?m)^Station ([0-9a-fA-F:]{17})")

        fun listed(dump: String, mac: String): Boolean =
            STATION.findAll(dump).any { it.groupValues[1].equals(mac, ignoreCase = true) }

        /** `iw dev AP station dump`, or null when it did not answer within 2 s or failed. */
        fun stationDump(ap: String): String? = runCatching {
            val process = ProcessBuilder("iw", "dev", ap, "station", "dump")
                .redirectError(ProcessBuilder.Redirect.DISCARD).start()
            if (!process.waitFor(2, TimeUnit.SECONDS)) {
                process.destroyForcibly()
                null
            } else if (process.exitValue() == 0) {
                process.inputStream.bufferedReader().readText()
            } else {
                null
            }
        }.getOrNull()
    }
}
