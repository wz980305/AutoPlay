package com.playport.server

import org.junit.Assert.assertEquals
import org.junit.Test

class StepTimesTest {
    private var now = 1_000L
    private fun times() = StepTimes(listOf("Bluetooth", "identification", "sign-in")) { now }

    @Test fun eachStepIsTheTimeSinceTheOneBefore() {
        val times = times()
        now += 4_100; times.done("Bluetooth")
        now += 1_204; times.done("identification")
        now += 1_296; times.done("sign-in")
        now += 9_000
        assertEquals("6.60 s: Bluetooth 4.10, identification 1.20, sign-in 1.30", times.toString())
    }

    /** The helper's line about the Bluetooth link comes on a thread of its own and may be read late. */
    @Test fun aStepThatEndsAfterALaterOneIsLeftOut() {
        val times = times()
        now += 500; times.done("identification")
        now += 10; times.done("Bluetooth"); times.done("identification"); times.done("something else")
        now += 90; times.done("sign-in")
        assertEquals("0.60 s: identification 0.50, sign-in 0.10", times.toString())
        assertEquals("0.00 s: ", times().toString())
    }
}
