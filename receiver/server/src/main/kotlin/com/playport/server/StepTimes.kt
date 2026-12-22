package com.playport.server

import java.util.Locale

/**
 * How long each step of connecting an iPhone took, for the one line the log keeps about it (review 2026-12-22): the
 * first invitation after a start takes some 4.5 s longer to be accepted than a later one (drive of 2026-12-20), and
 * the record named no step it could be blamed on. A step ends where the next one begins; one that ends twice, or
 * after a later one, is left out.
 */
internal class StepTimes(private val steps: List<String>, private val clock: () -> Long = { System.nanoTime() / 1_000_000 }) {
    private val started = clock()
    private val ended = arrayOfNulls<Long>(steps.size)

    @Synchronized
    fun done(step: String) {
        val index = steps.indexOf(step)
        if (index >= 0 && (index until steps.size).all { ended[it] == null }) ended[index] = clock()
    }

    /** "6.60 s: Bluetooth 4.10, identification 1.20, sign-in 1.30". */
    @Synchronized
    override fun toString(): String {
        var last = started
        val parts = steps.indices.mapNotNull { index ->
            val at = ended[index] ?: return@mapNotNull null
            "${steps[index]} ${seconds(at - last)}".also { last = at }
        }
        return "${seconds(last - started)} s: ${parts.joinToString(", ")}"
    }

    companion object {
        fun seconds(millis: Long): String = String.format(Locale.ROOT, "%.2f", millis / 1000.0)
    }
}
