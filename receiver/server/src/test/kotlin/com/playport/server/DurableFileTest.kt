package com.playport.server

import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.nio.file.Files
import java.nio.file.attribute.PosixFilePermissions

class DurableFileTest {
    @get:Rule val temporary = TemporaryFolder()
    private val directory get() = temporary.root.toPath().resolve("state/receiver")

    @Test fun replacesTheWholeFileForItsOwnerOnlyAndLeavesNothingBeside() {
        val file = directory.resolve("config.json")
        writeDurably(file, ByteArray(100_000) { 1 })
        writeDurably(file, "short".toByteArray())
        assertEquals("short", Files.readString(file))
        assertEquals("rw-------", PosixFilePermissions.toString(Files.getPosixFilePermissions(file)))
        assertEquals(listOf("config.json"), Files.list(directory).use { all -> all.map { it.fileName.toString() }.toList() })
    }

    /** What a write cut short by a power loss leaves beside the file is taken over by the next one. */
    @Test fun aHalfWrittenCopyIsNoObstacle() {
        val file = directory.resolve("config.json")
        writeDurably(file, "old".toByteArray())
        Files.writeString(directory.resolve("config.json.tmp"), "ne")
        assertEquals("old", Files.readString(file))
        writeDurably(file, "new".toByteArray())
        assertEquals("new", Files.readString(file))
    }

    @Test fun theIdentityIsKeptThisWayToo() {
        val first = AirPlayIdentityStore.loadOrCreate(directory)
        assertEquals("rw-------", PosixFilePermissions.toString(Files.getPosixFilePermissions(directory.resolve("airplay-identity.properties"))))
        assertArrayEquals(first.publicKey, AirPlayIdentityStore.loadOrCreate(directory).publicKey)
        assertTrue(Files.list(directory).use { all -> all.noneMatch { it.toString().endsWith(".tmp") } })
    }
}
