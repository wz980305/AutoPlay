package com.playport.server

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class CallRoundTest {
    private val phones = listOf("A", "B", "C")   // A was used last

    private fun CallRound.calls(count: Int, present: String? = null) = (1..count).map { next(phones, present) }.joinToString("")

    @Test fun theLastOneUsedIsCalledTwiceThenEverybodyInTurn() {
        val round = CallRound().apply { begin(0) }
        assertEquals("AABCABCABC", round.calls(10))
    }

    @Test fun theOnlyPhoneIsCalledAgainAndAgain() {
        val round = CallRound().apply { begin(0) }
        assertEquals("AAAA", (1..4).map { round.next(listOf("A")) }.joinToString(""))
        assertNull("nobody is paired", CallRound().apply { begin(0) }.next(emptyList()))
    }

    @Test fun callsMadeRightAfterTheStartCount() {
        // The box had called the last one twice by itself when the page opened: it is somebody else's turn.
        val round = CallRound().apply { begin(0, mapOf("A" to 2)) }
        assertEquals("BCABC", round.calls(5))
    }

    @Test fun aPhoneOnTheBoxsWifiGoesFirstWithoutKeepingTheOthersFromTheirTurn() {
        val round = CallRound().apply { begin(0) }
        assertEquals("A", round.next(phones))
        assertEquals("C is there and is called next, but not for ever", "CCABCAB", round.calls(7, present = "C"))
    }

    @Test fun aRoundEndsByItselfAndGoesOnForWhoeverComesBack() {
        val round = CallRound(windowMs = 100)
        assertFalse(round.on(0))
        round.begin(1_000)
        assertFalse("nobody called yet", round.begun)
        round.next(phones)
        assertTrue(round.begun)
        assertTrue(round.on(1_099))
        assertFalse(round.on(1_100))
        round.begin(1_050)   // the page came back meanwhile: longer, and the count goes on
        assertTrue(round.on(1_149))
        assertEquals("ABC", round.calls(3))
        round.begin(2_000)   // a new one
        assertFalse(round.begun)
        assertEquals("AAB", round.calls(3))
        round.end()
        assertFalse(round.on(2_001))
    }
}
