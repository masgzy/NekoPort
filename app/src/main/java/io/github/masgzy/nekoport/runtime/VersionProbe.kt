package io.github.masgzy.nekoport.runtime

import java.io.ByteArrayOutputStream
import java.util.concurrent.ExecutionException
import java.util.concurrent.FutureTask
import java.util.concurrent.TimeUnit
import java.util.concurrent.TimeoutException

/** Shared probe for processes started with redirectErrorStream(true). No Android dependencies. */
internal object VersionProbe {
    private const val MAX_OUTPUT_BYTES = 64 * 1024

    /**
     * Drain concurrently with waitFor, retaining only a bounded UTF-8 prefix.
     * The same deadline covers process exit AND output EOF (a descendant may
     * inherit stdout). Even a single line of unlimited length stays bounded.
     * Nonzero exits still yield banners, as some binaries use them for -v.
     */
    fun capture(
        process: Process,
        timeoutMillis: Long = 5_000,
        maxOutputBytes: Int = MAX_OUTPUT_BYTES,
    ): String? {
        val started = System.nanoTime()
        val budget = TimeUnit.MILLISECONDS.toNanos(timeoutMillis)
        fun remaining() = (budget - (System.nanoTime() - started)).coerceAtLeast(0)

        val reader = FutureTask {
            process.inputStream.use { input ->
                val output = ByteArrayOutputStream(minOf(maxOutputBytes, 8192))
                val buffer = ByteArray(4096)
                while (true) {
                    val count = input.read(buffer)
                    if (count < 0) break
                    val retained = minOf(count, maxOutputBytes - output.size())
                    if (retained > 0) output.write(buffer, 0, retained)
                    // Keep draining after truncation, or the child can block
                    // on a full pipe and never reach process exit.
                }
                output.toString(Charsets.UTF_8.name())
            }
        }
        try {
            require(timeoutMillis > 0)
            require(maxOutputBytes > 0)
            Thread(reader, "version-probe-reader").apply { isDaemon = true }.start()
            if (!process.waitFor(remaining(), TimeUnit.NANOSECONDS)) return null
            return reader.get(remaining(), TimeUnit.NANOSECONDS)
        } catch (_: TimeoutException) {
            return null
        } catch (_: ExecutionException) {
            return null
        } catch (_: InterruptedException) {
            Thread.currentThread().interrupt()
            return null
        } finally {
            reader.cancel(true)
            // Process.destroyForcibly() itself may close streams. A synchronous
            // destroy/close can wait for the monitor held by a blocked read(),
            // defeating the deadline. Reap and close off the caller thread.
            Thread({
                runCatching { process.destroyForcibly() }
                runCatching { process.outputStream.close() }
                runCatching { process.inputStream.close() }
                runCatching { process.errorStream.close() }
            }, "version-probe-cleanup").apply { isDaemon = true }.start()
        }
    }

    /** Preserve the details dialog's existing warning/blank-line filtering. */
    fun details(text: String): String? = text.lineSequence()
        .filter { it.isNotBlank() && !it.contains("[Warning]") }
        .joinToString("\n")
        .trim()
        .ifBlank { null }
}
