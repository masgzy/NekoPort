package io.github.masgzy.nekoport.runtime

import java.io.File
import java.io.InputStream

/** Bounds the log file, not the amount of stdout consumed from a live server. */
internal object ProcessLogPump {
    fun drain(input: InputStream, logFile: File, maxBytes: Long) {
        require(maxBytes >= 0)
        // A full disk or an unwritable log must not close the server's stdout
        // pipe either. Disable logging on write failure but keep draining it.
        val output = runCatching { logFile.outputStream() }.getOrNull()
        var logging = output != null
        var written = 0L
        var truncated = false
        try {
            input.use { source ->
                val buffer = ByteArray(8192)
                while (true) {
                    val count = source.read(buffer)
                    if (count < 0) break
                    if (count == 0 || !logging) continue
                    try {
                        val keep = minOf(count.toLong(), maxBytes - written).toInt()
                        if (keep > 0) {
                            output!!.write(buffer, 0, keep)
                            written += keep
                        }
                        if (keep < count && !truncated) {
                            output!!.write(
                                "\n[nekoport] log truncated: launch output exceeded $maxBytes bytes in this session\n"
                                    .toByteArray(Charsets.UTF_8),
                            )
                            truncated = true
                        }
                        output!!.flush()
                        if (truncated) logging = false
                    } catch (_: Exception) {
                        logging = false
                    }
                }
            }
        } finally {
            runCatching { output?.close() }
        }
    }
}
