package com.playport.server

/**
 * Notices that an iPhone is back on the box's Wi-Fi after having been away, while CarPlay is let go for want of a page
 * (review 2027-01-02).
 *
 * A session that nobody watches is released after five minutes (CarPlayServer.IDLE_RELEASE_MS), and from then on the box
 * invited nobody until a page opened. On a box that stays powered through a stop that is every later start of the
 * day: on 2026-12-28 the iPhone had been back on the Wi-Fi for 34 s when the page opened, and the first picture came
 * 4.7 s after that, against 0.4 s when CarPlay is connected already (the morning of that day, and 14 of the 15 recorded
 * starts from power-on, where the box calls by itself). An iPhone that comes back is somebody getting in: it is called
 * once, ahead of the page, and the session has the usual five minutes to be looked at.
 *
 * Only a return counts. The iPhone whose session was released is still there, and calling it again would keep CarPlay
 * up for as long as it stays, which is what the release is against (an iPhone ran hot at home beside a box that was on
 * all day, 2026-10-13). So it has to have been off the access point's station list for [awayMs] first: shorter
 * absences are the Wi-Fi dropping for a moment. The list is the cheap look (`iw`, no process of the phone helper, no
 * address requests on the air) and is taken every [everyMs]; the helper is asked once somebody is back, and for
 * [tryMs] from then, since an iPhone that has only just joined may not answer it yet.
 */
internal class ReturnWatch(
    private val awayMs: Long = AWAY_MS,
    private val everyMs: Long = EVERY_MS,
    private val tryMs: Long = TRY_MS,
) {
    private var lookedAt = Long.MIN_VALUE / 2
    private var goneSince: Long? = null
    private var backAt: Long? = null

    /** How long the one that is back had been away, in whole minutes, for the log. */
    @get:Synchronized var awayMinutes = 0L
        private set

    /**
     * One look at [now]. [listed]: whether an added iPhone is among the access point's stations, null when that cannot
     * be said (then nothing is concluded). True while one is back after [awayMs] away and has not been [called] yet.
     */
    @Synchronized fun back(now: Long, listed: () -> Boolean?): Boolean {
        if (backAt == null && now - lookedAt < everyMs) return false
        lookedAt = now
        val here = listed() ?: return false
        if (!here) {
            backAt = null
            if (goneSince == null) goneSince = now
            return false
        }
        goneSince?.let { since ->
            if (now - since >= awayMs) {
                backAt = now
                awayMinutes = (now - since) / 60_000
            }
        }
        goneSince = null
        val at = backAt ?: return false
        if (now - at > tryMs) {
            backAt = null
            return false
        }
        return true
    }

    /** The one that came back has been called: the next call needs another absence. */
    @Synchronized fun called() {
        backAt = null
    }

    /** Nothing is known any more: CarPlay is connected again, a page is looked at, or nobody may be called. */
    @Synchronized fun reset() {
        lookedAt = Long.MIN_VALUE / 2
        goneSince = null
        backAt = null
    }

    companion object {
        /** Away for at least this long. A drop of the Wi-Fi is over in seconds (StationWatch ends a session after 6). */
        const val AWAY_MS = 120_000L
        /** Between two looks at the station list while nobody is expected: every third look of the supervisor. */
        const val EVERY_MS = 6_000L
        /** For how long after a return the helper is asked who it is. */
        const val TRY_MS = 30_000L
    }
}
