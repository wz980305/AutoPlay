package com.playport.server

import java.nio.ByteBuffer
import java.nio.channels.FileChannel
import java.nio.file.Files
import java.nio.file.Path
import java.nio.file.StandardCopyOption.ATOMIC_MOVE
import java.nio.file.StandardCopyOption.REPLACE_EXISTING
import java.nio.file.StandardOpenOption.CREATE
import java.nio.file.StandardOpenOption.READ
import java.nio.file.StandardOpenOption.TRUNCATE_EXISTING
import java.nio.file.StandardOpenOption.WRITE
import java.nio.file.attribute.PosixFilePermission.OWNER_READ
import java.nio.file.attribute.PosixFilePermission.OWNER_WRITE

/**
 * Replaces [file], readable by its owner only, so that a power cut leaves the old content or the new one and never an
 * empty file: a box in a car is switched off by cutting its power. Written and flushed beside it, then renamed, and the
 * rename flushed too. One way for every file the receiver keeps (review 2026-12-22): the settings and the pairings each
 * had their own, and the AirPlay identity had none. Not for two writers of one file at a time.
 */
internal fun writeDurably(file: Path, bytes: ByteArray) {
    Files.createDirectories(file.parent)
    val temporary = file.resolveSibling("${file.fileName}.tmp")
    FileChannel.open(temporary, CREATE, WRITE, TRUNCATE_EXISTING).use { channel ->
        try {
            Files.setPosixFilePermissions(temporary, setOf(OWNER_READ, OWNER_WRITE))
        } catch (_: UnsupportedOperationException) {
            // Non-POSIX filesystems keep default permissions.
        }
        val buffer = ByteBuffer.wrap(bytes)
        while (buffer.hasRemaining()) channel.write(buffer)
        channel.force(true)
    }
    Files.move(temporary, file, REPLACE_EXISTING, ATOMIC_MOVE)
    FileChannel.open(file.parent, READ).use { it.force(true) }
}
