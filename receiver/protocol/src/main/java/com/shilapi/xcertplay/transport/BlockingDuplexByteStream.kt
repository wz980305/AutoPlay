package com.shilapi.xcertplay.transport

import java.io.Closeable

/**
 * A blocking, ordered, full-duplex byte stream.
 *
 * [recv] returns `null` only when its timeout expires or [wake] ends the wait, and an empty array
 * after the peer has ended its output. Implementations may split or coalesce writes arbitrarily. Calls belong on a
 * worker thread, never Android's main thread.
 */
interface BlockingDuplexByteStream : Closeable {
    fun send(data: ByteArray)

    fun recv(maxBytes: Int, timeoutMillis: Long): ByteArray?

    /**
     * Ends a [recv] that is waiting, as if its time had run out (`null`); with none waiting, the next one. Called from
     * other threads: the link's pump both reads and writes, and without this what it had to write waited for its read
     * to time out ([Iap2LinkChannel]). A stream that cannot do it may ignore the call.
     */
    fun wake() {}

    override fun close()
}
