package com.playport.server

/**
 * Whom to invite while somebody waits in front of the page (review 2026-12-27).
 *
 * Until 1.8.4 the box invited one iPhone, the last one used, during the first minute after its start, and from then on
 * only a phone it saw on its own Wi-Fi. A driver who came to a car that had been charging, or whose partner had driven
 * last, read 「等待 iPhone」 for as long as they liked: at least eight of the starts in the seven drive records had spent
 * their invitations before anybody sat down. Now a page that opens, comes back or is tapped begins a round: every
 * paired iPhone in turn, the last one used first, until CarPlay is up or [windowMs] have passed.
 *
 * The last one used is called twice before the next has its turn. In the drive records 20 of 22 starts whose iPhone
 * answered at all had it answer the first invitation and one the second; a third in a row never helped.
 *
 * A round needs a page that somebody opened or touched, and it ends: a phone that has gone into the house with its
 * owner is not to be pulled off the Wi-Fi there by a page left open in the car. Without a page only the last one used
 * is invited, as before.
 */
internal class CallRound(private val windowMs: Long = WINDOW_MS) {
    private val called = HashMap<String, Int>()
    private var until = Long.MIN_VALUE / 2
    /** Whether this round has called anybody yet. */
    @get:Synchronized var begun = false
        private set

    /** Somebody is there at [now]. A round that is running goes on for as long again and keeps its count; [before] is how
     *  often each phone has been called already when a new one begins (the box's own calls after its start). */
    @Synchronized fun begin(now: Long, before: Map<String, Int> = emptyMap()) {
        if (!on(now)) {
            called.clear()
            called.putAll(before)
            begun = false
        }
        until = now + windowMs
    }

    @Synchronized fun on(now: Long): Boolean = now < until

    @Synchronized fun end() {
        until = Long.MIN_VALUE / 2
        called.clear()
    }

    /** The next one to call: [phones] are the paired ones, the last one used first; [present] is one seen on the box's
     *  Wi-Fi just now, which goes first as long as it has not been called more than the others. */
    @Synchronized fun next(phones: List<String>, present: String? = null): String? {
        fun turn(phone: String) = (called[phone] ?: 0) - when (phone) {
            present -> 2
            phones.first() -> 1
            else -> 0
        }
        // The first of those with the lowest number, in the order given.
        val phone = phones.minByOrNull(::turn) ?: return null
        called.merge(phone, 1, Int::plus)
        begun = true
        return phone
    }

    companion object {
        const val WINDOW_MS = 180_000L
    }
}
