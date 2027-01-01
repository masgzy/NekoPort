package io.github.masgzy.nekoport.runtime

import org.junit.Assert.*
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.io.ByteArrayInputStream
import java.io.File
import java.io.InputStream
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicReference

class ProcessLogPumpTest {
    @get:Rule
    val temporary = TemporaryFolder()

    @Test
    fun preservesSmallOutputExactly() {
        val bytes = "hello\r\n世界\nwithout trailing newline".toByteArray()
        val log = temporary.newFile()
        ProcessLogPump.drain(ByteArrayInputStream(bytes), log, 1024)
        assertArrayEquals(bytes, log.readBytes())
    }

    @Test
    fun truncatesHugeUnbrokenOutputButDrainsAllBytes() {
        val source = CountingInput(2 * 1024 * 1024)
        val log = temporary.newFile()
        ProcessLogPump.drain(source, log, 1024)

        assertEquals(2 * 1024 * 1024, source.consumed)
        assertTrue(source.closed)
        assertTrue(log.length() < 1200)
        assertEquals("x".repeat(1024), log.readText().substringBefore("\n[nekoport]"))
        assertEquals(1, Regex("log truncated").findAll(log.readText()).count())
    }

    @Test
    fun exactCapDoesNotAddTruncationMarker() {
        val log = temporary.newFile()
        ProcessLogPump.drain(ByteArrayInputStream(ByteArray(1024) { 120 }), log, 1024)
        assertEquals(1024L, log.length())
        assertFalse(log.readText().contains("log truncated"))
    }

    @Test
    fun zeroCapStillDrainsOutput() {
        val source = CountingInput(100_000)
        val log = temporary.newFile()
        ProcessLogPump.drain(source, log, 0)
        assertEquals(100_000, source.consumed)
        assertTrue(log.readText().startsWith("\n[nekoport] log truncated"))
    }

    @Test
    fun unwritableLogDoesNotStopDraining() {
        val source = CountingInput(100_000)
        ProcessLogPump.drain(source, temporary.newFolder(), 1024)
        assertEquals(100_000, source.consumed)
        assertTrue(source.closed)
    }

    @Test(timeout = 15_000)
    fun realChildKeepsRunningAndWritingAfterLogCap() {
        val ready = temporary.root.resolve("ready")
        val classpath = listOf(
            System.getProperty("java.class.path"),
            File(WriterFixture::class.java.protectionDomain.codeSource.location.toURI()).path,
            File(Unit::class.java.protectionDomain.codeSource.location.toURI()).path,
        ).joinToString(File.pathSeparator)
        val process = ProcessBuilder(
            File(System.getProperty("java.home"), "bin/java").path,
            "-cp", classpath, WriterFixture::class.java.name, ready.path,
        ).redirectErrorStream(true).start()
        val failure = AtomicReference<Throwable>()
        val log = temporary.newFile()
        val pump = Thread {
            try {
                ProcessLogPump.drain(process.inputStream, log, 1024)
            } catch (error: Throwable) {
                failure.set(error)
            }
        }.apply { isDaemon = true; start() }
        try {
            val deadline = System.nanoTime() + TimeUnit.SECONDS.toNanos(8)
            while (!ready.exists() && process.isAlive && System.nanoTime() < deadline) Thread.sleep(10)
            assertTrue("Child must write far beyond the log cap", ready.exists())
            assertTrue("Child must remain alive until explicitly released", process.isAlive)
            process.outputStream.use { it.write(1); it.flush() }
            assertTrue(process.waitFor(3, TimeUnit.SECONDS))
            assertEquals(0, process.exitValue())
            pump.join(2000)
            assertFalse("Pump should finish at EOF", pump.isAlive)
            assertNull(failure.get())
            assertTrue(log.length() < 1200)
            assertEquals(1, Regex("log truncated").findAll(log.readText()).count())
        } finally {
            process.destroyForcibly()
            process.waitFor(3, TimeUnit.SECONDS)
            pump.join(2000)
        }
    }

    private class CountingInput(private val total: Int) : InputStream() {
        var consumed = 0
        var closed = false

        override fun read(): Int = if (consumed < total) { consumed++; 120 } else -1

        override fun read(buffer: ByteArray, offset: Int, length: Int): Int {
            if (consumed == total) return -1
            val count = minOf(length, total - consumed)
            buffer.fill(120.toByte(), offset, offset + count)
            consumed += count
            return count
        }

        override fun close() { closed = true }
    }

    object WriterFixture {
        @JvmStatic
        fun main(args: Array<String>) {
            val buffer = ByteArray(8192) { 120 }
            repeat(256) { System.out.write(buffer) }
            System.out.flush()
            check(!System.out.checkError()) { "stdout was closed prematurely" }
            File(args[0]).writeText("written")
            System.`in`.read()
        }
    }
}
