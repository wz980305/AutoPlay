package com.playport.server

import java.nio.file.Files
import java.nio.file.Path
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.doubleOrNull

/**
 * What the box knows while a page waits for CarPlay (review 2026-12-27). Until 1.8.4 the waiting screen said
 * 「等待 iPhone」 and nothing else, whatever the reason: no iPhone added, Bluetooth down, the identity files missing, an
 * iPhone out of reach or one that had forgotten the box. The box knew each of them and said it on a page of its own.
 */
@Serializable
data class BoxNote(
    /** How many iPhones are added to the box; null: not known yet (Bluetooth is still coming up). */
    val phones: Int? = null,
    /** "calling" an iPhone over Bluetooth, "joining": it said yes and is joining the box's Wi-Fi; null: neither. */
    val step: String? = null,
    /** The name of the iPhone [step] and [why] are about. */
    val phone: String? = null,
    /** Why its last invitation came to nothing: "absent", "refused", "wifi" (it said yes and never joined), "unpaired". */
    val why: String? = null,
    /** What keeps the box from inviting anybody: "identity" (no files) or "identity-unusable", "bluetooth" (coming up)
     *  or "bluetooth-failed". */
    val lacks: String? = null,
    /** CarPlay was ended on the box's own page and waits to be asked for. */
    val ended: Boolean = false,
    /** The processor is being held back for heat. */
    val hot: Boolean = false,
    /** A new version is there to install, or is being installed. */
    val update: String? = null,
)

/**
 * The files the box's other programs keep, read when they change: status.json of the supervisor (status_model.py), the
 * iPhones the phone helper knows (phone-presence.json) and what the box's own page asked for (release-request.json).
 * Anything missing or unreadable is left out.
 */
internal class BoxFiles(status: Path?, presence: Path?, release: Path?, private val bootId: () -> String = ::kernelBootId) {
    private val statusFile = Watched(status)
    private val presenceFile = Watched(presence)
    private val releaseFile = Watched(release)
    private val grantFile = Watched(presence?.resolveSibling("pairing-request.json"))

    /** What the status file says of the box as a whole; the rest of the note is the receiver's own. */
    fun status(): BoxNote {
        val status = statusFile.read() ?: return BoxNote()
        fun state(domain: String) = status.at(domain, "state")
        val bluetooth = state("bluetooth")
        return BoxNote(
            lacks = when {
                state("identity") == "missing" -> "identity"
                bluetooth == "failed" -> "bluetooth-failed"
                bluetooth == "starting" -> "bluetooth"
                else -> null
            },
            hot = (status["slowed"] as? JsonPrimitive)?.booleanOrNull == true,
            update = state("update")?.takeIf { it == "available" || it == "installing" },
        )
    }

    /** An iPhone that was added to the box, by its Bluetooth address, and what it calls itself. */
    data class Phone(val address: String, val name: String)

    /** The paired iPhones, the last one used first; null: the helper has not been able to ask Bluetooth yet. */
    fun phones(): List<Phone>? {
        val state = presenceFile.read() ?: return null
        val paired = (state["paired"] as? JsonArray)?.mapNotNull { it.text() } ?: return null
        val names = state["names"] as? JsonObject
        val last = state["last_phone"].text()
        val known = (state["phones"] as? JsonObject)?.keys.orEmpty().toList()
        return paired.sortedWith(compareBy({ it != last }, { known.indexOf(it).let { at -> if (at < 0) Int.MAX_VALUE else at } }, { it }))
            .map { Phone(it, names?.get(it).text()?.takeIf { name -> name.isNotBlank() && name != it } ?: "iPhone") }
    }

    /** The Wi-Fi addresses the added iPhones have had on the box's networks, as the access point lists its stations
     *  (lower case, with colons). The phone helper learns them from each session; one it has not seen yet has none. */
    fun wifiAddresses(): Set<String> {
        val state = presenceFile.read() ?: return emptySet()
        val paired = (state["paired"] as? JsonArray)?.mapNotNull { it.text() }?.toSet() ?: return emptySet()
        val phones = state["phones"] as? JsonObject ?: return emptySet()
        return phones.filterKeys { it in paired }.values.flatMap { phone ->
            ((phone as? JsonObject)?.get("networks") as? JsonObject)?.values.orEmpty().mapNotNull { network ->
                (network as? JsonObject)?.get("mac").text()?.lowercase()?.replace(":", "")
                    ?.takeIf { it.matches(WIFI_ADDRESS) }?.chunked(2)?.joinToString(":")
            }
        }.toSet()
    }

    /** What the box's own page asked for: CarPlay over, and nobody invited until [untilMs] (null: until asked for). */
    data class Release(val id: String, val untilMs: Long?)

    fun release(): Release? {
        val request = releaseFile.read() ?: return null
        return Release(request["id"].text() ?: return null, request["until"].number()?.let { (it * 1000).toLong() })
    }

    /** The iPhone the box's page gave the next turn (接入 CarPlay, or one that has just been added), while that holds. */
    fun granted(nowMs: Long): String? {
        val grant = grantFile.read() ?: return null
        return grant["phone"].text()?.takeIf { grant["boot"].text() == bootId() && nowMs < (grant["expires"].number() ?: 0.0) * 1000 }
    }

    private fun JsonObject.at(first: String, second: String): String? = (this[first] as? JsonObject)?.get(second).text()
    private fun JsonElement?.text(): String? = (this as? JsonPrimitive)?.contentOrNull
    private fun JsonElement?.number(): Double? = (this as? JsonPrimitive)?.doubleOrNull

    /** One file, read again when its time or size changed. The box's programs replace their files whole. */
    private class Watched(private val file: Path?) {
        private var seen: Any? = null
        private var value: JsonObject? = null

        @Synchronized fun read(): JsonObject? {
            if (file == null) return null
            val mark = runCatching { Files.getLastModifiedTime(file) to Files.size(file) }.getOrNull()
            if (mark == null) {
                seen = null
                value = null
            } else if (mark != seen) {
                value = runCatching { Json.parseToJsonElement(Files.readString(file)) as? JsonObject }.getOrNull()
                seen = mark
            }
            return value
        }
    }

    companion object {
        private val WIFI_ADDRESS = Regex("[0-9a-f]{12}")

        private fun kernelBootId(): String =
            runCatching { Files.readString(Path.of("/proc/sys/kernel/random/boot_id")).trim() }.getOrDefault("")

        /** As the box's launcher names them (run-receiver.py); a receiver started by hand knows none of them. */
        fun fromEnvironment(env: Map<String, String>): BoxFiles {
            fun file(name: String) = env[name]?.takeIf { it.isNotBlank() }?.let(Path::of)
            return BoxFiles(file("CARPLAY_STATUS_FILE"), file("CARPLAY_PRESENCE_STATE"), file("CARPLAY_RELEASE_FILE"))
        }
    }
}
