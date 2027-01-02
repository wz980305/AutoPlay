package com.playport.server

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/** CarPlay is let go for want of a page: only an iPhone that went away and is back is called (2026-12-28: 34 s on the
 *  Wi-Fi before the page opened, and 4.7 s from there to the first picture). */
class ReturnWatchTest {
    private val minute = 60_000L
    private fun watch() = ReturnWatch(awayMs = 2 * minute, everyMs = 6_000, tryMs = 30_000)
    private var looks = 0
    private fun ReturnWatch.at(now: Long, listed: Boolean?) = back(now) { looks++; listed }

    @Test fun theOneThatWasLetGoAndStayedIsNotCalled() {
        val watch = watch()
        for (second in 0L..600L step 6) assertFalse(watch.at(second * 1000, true))
    }

    @Test fun goneForAWhileAndBackIsAReturnUntilItIsCalled() {
        val watch = watch()
        assertFalse(watch.at(0, true))
        assertFalse("gone", watch.at(6_000, false))
        assertFalse("still gone", watch.at(3 * minute, false))
        assertTrue("back after " + 17 + " minutes", watch.at(17 * minute + 6_000, true))
        assertEquals(17, watch.awayMinutes)
        // The helper may not know it yet: the answer stays yes at every look, also the supervisor's own (2 s).
        assertTrue(watch.at(17 * minute + 8_000, true))
        watch.called()
        assertFalse("called once", watch.at(17 * minute + 14_000, true))
        assertFalse(watch.at(40 * minute, true))
    }

    @Test fun aDropOfTheWifiIsNoReturn() {
        val watch = watch()
        assertFalse(watch.at(0, true))
        assertFalse(watch.at(6_000, false))
        assertFalse("back within two minutes", watch.at(minute, true))
        assertFalse("and the time away does not add up over drops", watch.at(minute + 6_000, false))
        assertFalse(watch.at(2 * minute + 30_000, true))
    }

    @Test fun whoeverIsNotFoundInTimeIsLeftAlone() {
        val watch = watch()
        assertFalse(watch.at(0, false))
        assertTrue(watch.at(5 * minute, true))
        assertTrue("for half a minute", watch.at(5 * minute + 30_000, true))
        assertFalse(watch.at(5 * minute + 32_000, true))
        assertFalse("until it has been away again", watch.at(9 * minute, true))
        assertFalse(watch.at(9 * minute + 6_000, false))
        assertTrue(watch.at(12 * minute, true))
    }

    @Test fun aListThatCannotBeReadSaysNothing() {
        val watch = watch()
        assertFalse(watch.at(0, false))
        assertFalse("not read: neither here nor gone", watch.at(3 * minute, null))
        assertTrue("the time away runs on", watch.at(3 * minute + 6_000, true))
        assertFalse("nor does it end a return", watch.at(3 * minute + 8_000, null))
        assertTrue(watch.at(3 * minute + 10_000, true))
        assertFalse("gone again before it was called: nothing to call", watch.at(3 * minute + 12_000, false))
    }

    @Test fun theListIsLookedAtEverySixSecondsAndAtEveryLookOnceSomebodyIsBack() {
        val watch = watch()
        for (second in 0L..58L step 2) watch.at(second * 1000, false)
        assertEquals("one look in three", 10, looks)
        looks = 0
        for (second in 0L..10L step 2) watch.at(10 * minute + second * 1000, true)
        assertEquals(6, looks)
    }

    @Test fun whatWasSeenBeforeIsForgottenOnceCarPlayIsBackOrAPageIsLookedAt() {
        val watch = watch()
        assertFalse(watch.at(0, false))
        watch.reset()
        assertFalse("here at the first look after it: no absence is known", watch.at(10 * minute, true))
    }
}
