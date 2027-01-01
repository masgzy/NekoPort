package io.github.masgzy.nekoport.runtime

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.ByteArrayInputStream
import java.io.ByteArrayOutputStream
import java.io.IOException
import java.io.InputStream
import java.io.PipedInputStream
import java.io.PipedOutputStream
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicBoolean
import java.util.concurrent.atomic.AtomicReference

class VersionProbeTest {
    @Test(timeout = 5_000)
    fun preservesBannerAndFiltersOnlyWarningAndBlankLines() {
        val banner = "\n[Warning] noisy startup\nPHP 8.4.1 (cli)\n\nCopyright upstream\n"
        val process = ProbeProcess(ByteArrayInputStream(banner.toByteArray()), exited = true)

        val output = VersionProbe.capture(process, timeoutMillis = 1_000)

        assertEquals(banner, output)
        assertEquals("PHP 8.4.1 (cli)\nCopyright upstream", VersionProbe.details(output!!))
        assertNull(VersionProbe.details("\n[Warning] only a warning\n  \n"))
        assertTrue(process.destroyed.await(1, TimeUnit.SECONDS))
        assertTrue(process.streamsClosed.await(1, TimeUnit.SECONDS))
    }

    @Test(timeout = 5_000)
    fun drainsHugeOutputWithoutNewlinesAfterCaptureLimit() {
        // A real bounded pipe supplies backpressure: stopping at the capture
        // limit would block the writer, preventing our fake process from exiting.
        val input = PipedInputStream(1024)
        val writer = PipedOutputStream(input)
        val process = ProbeProcess(input)
        val failure = AtomicReference<Throwable?>()
        val producer = Thread {
            try {
                writer.use {
                    val block = ByteArray(8192) { 'x'.code.toByte() }
                    repeat(256) { writer.write(block) }
                }
            } catch (error: Throwable) {
                failure.set(error)
            } finally {
                process.finish()
            }
        }.apply { isDaemon = true }
        producer.start()
        try {
            assertEquals(
                "x".repeat(1024),
                VersionProbe.capture(process, timeoutMillis = 2_000, maxOutputBytes = 1024),
            )
            producer.join(1_000)
            assertFalse(producer.isAlive)
            assertNull(failure.get())
        } finally {
            // The pipe has no held-read monitor, so this also releases the
            // producer if an assertion fails.
            writer.close()
            input.close()
        }
    }

    @Test(timeout = 5_000)
    fun exitedProcessWithStdoutNeverEndingStillTimesOutWithoutBlockingOnClose() {
        val input = StalledInput()
        val process = ProbeProcess(input, exited = true)
        val started = System.nanoTime()
        try {
            assertNull(VersionProbe.capture(process, timeoutMillis = 150))
            assertTrue(elapsedMillis(started) < 2_000)
            assertTrue(input.readStarted.await(1, TimeUnit.SECONDS))
            assertTrue(process.destroyed.await(1, TimeUnit.SECONDS))
        } finally {
            input.release.countDown()
        }
        assertTrue(process.streamsClosed.await(1, TimeUnit.SECONDS))
    }

    @Test(timeout = 5_000)
    fun processThatNeverExitsTimesOutAndIsDestroyedEvenWhenStdoutEnds() {
        val process = ProbeProcess(ByteArrayInputStream(byteArrayOf()))
        val started = System.nanoTime()

        assertNull(VersionProbe.capture(process, timeoutMillis = 100))

        assertTrue(elapsedMillis(started) < 2_000)
        assertTrue(process.destroyed.await(1, TimeUnit.SECONDS))
        assertTrue(process.streamsClosed.await(1, TimeUnit.SECONDS))
    }

    @Test(timeout = 5_000)
    fun interruptionRestoresFlagAndSchedulesCleanup() {
        val process = ProbeProcess(ByteArrayInputStream(byteArrayOf()))
        val restored = AtomicBoolean()
        val result = AtomicReference<String?>("not completed")
        val caller = Thread {
            result.set(VersionProbe.capture(process, timeoutMillis = 10_000))
            restored.set(Thread.currentThread().isInterrupted)
        }.apply { isDaemon = true }
        caller.start()
        try {
            assertTrue(process.waitStarted.await(1, TimeUnit.SECONDS))
            caller.interrupt()
            caller.join(1_000)
            assertFalse(caller.isAlive)
            assertNull(result.get())
            assertTrue(restored.get())
            assertTrue(process.destroyed.await(1, TimeUnit.SECONDS))
            assertTrue(process.streamsClosed.await(1, TimeUnit.SECONDS))
        } finally {
            caller.interrupt()
            process.finish()
        }
    }

    @Test(timeout = 5_000)
    fun readFailureReturnsNullAndStillCleansUp() {
        val input = object : InputStream() {
            override fun read(): Int = throw IOException("broken stdout")
        }
        val process = ProbeProcess(input, exited = true)

        assertNull(VersionProbe.capture(process, timeoutMillis = 1_000))
        assertTrue(process.destroyed.await(1, TimeUnit.SECONDS))
        assertTrue(process.streamsClosed.await(1, TimeUnit.SECONDS))
    }

    @Test(timeout = 5_000)
    fun nonzeroExitStillReturnsVersionBanner() {
        val process = ProbeProcess(
            ByteArrayInputStream("nginx/1.28.0\n".toByteArray()),
            exited = true,
            status = 1,
        )

        assertEquals("nginx/1.28.0\n", VersionProbe.capture(process, timeoutMillis = 1_000))
    }

    private fun elapsedMillis(started: Long) =
        TimeUnit.NANOSECONDS.toMillis(System.nanoTime() - started)

    /** Simulates a pipe read that ignores interruption and holds close's lock. */
    private class StalledInput : InputStream() {
        val readStarted = CountDownLatch(1)
        val release = CountDownLatch(1)

        @Synchronized
        override fun read(): Int {
            readStarted.countDown()
            while (release.count > 0) {
                try {
                    release.await()
                } catch (_: InterruptedException) {
                    // Native pipe reads need not respond to Thread.interrupt().
                }
            }
            return -1
        }

        @Synchronized
        override fun close() = Unit
    }

    private class ProbeProcess(
        private val stdout: InputStream,
        exited: Boolean = false,
        private val status: Int = 0,
    ) : Process() {
        private val finished = CountDownLatch(if (exited) 0 else 1)
        val destroyed = CountDownLatch(1)
        val waitStarted = CountDownLatch(1)
        val streamsClosed = CountDownLatch(1)
        private val stdin = ByteArrayOutputStream()
        private val stderr = object : ByteArrayInputStream(byteArrayOf()) {
            override fun close() {
                streamsClosed.countDown()
                super.close()
            }
        }

        fun finish() = finished.countDown()
        override fun getInputStream() = stdout
        override fun getErrorStream() = stderr
        override fun getOutputStream() = stdin

        override fun waitFor(): Int {
            waitStarted.countDown()
            finished.await()
            return status
        }

        override fun waitFor(timeout: Long, unit: TimeUnit): Boolean {
            waitStarted.countDown()
            return finished.await(timeout, unit)
        }

        override fun exitValue(): Int {
            if (finished.count > 0) throw IllegalThreadStateException("still running")
            return status
        }

        override fun destroy() {
            destroyed.countDown()
            finish()
        }

        override fun destroyForcibly(): Process {
            destroy()
            return this
        }
    }
}
