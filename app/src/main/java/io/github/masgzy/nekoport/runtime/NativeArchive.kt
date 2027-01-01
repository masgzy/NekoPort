package io.github.masgzy.nekoport.runtime

import java.io.File
import java.io.FilterInputStream
import java.io.InputStream
import java.nio.file.Files
import java.nio.file.LinkOption.NOFOLLOW_LINKS
import java.security.MessageDigest
import org.apache.commons.compress.archivers.tar.TarArchiveInputStream
import org.apache.commons.compress.archivers.tar.TarUtils
import org.apache.commons.compress.compressors.gzip.GzipCompressorInputStream

/** Pure JVM extraction boundary. Never executes a downloaded binary. */
internal object NativeArchive {
    private const val MAX_ARCHIVE = 256L * 1024 * 1024
    private const val MAX_UNPACKED = 1024L * 1024 * 1024
    private const val MAX_BUNDLE = 2L * 1024 * 1024
    private const val MAX_ENTRIES = 100_000

    fun extract(archive: File, destination: File, release: NativeRelease): NativeBundle {
        var created = false
        try {
            require(release.archiveBytes in 1..MAX_ARCHIVE) { "archive size limit" }
            require(release.unpackedBytes in 1..MAX_UNPACKED) { "unpacked size limit" }
            require(Regex("[0-9a-f]{64}").matches(release.archiveSha256)) { "invalid archive SHA256" }
            require(!Files.exists(destination.toPath(), NOFOLLOW_LINKS)) { "destination already exists" }
            archive.inputStream().use { input ->
                val checked = AuthenticatedInput(input, release)
                checked.copyTo(NullOutput)
                checked.verify()
            }
            // createDirectory is atomic and does not create or take ownership of any parent.
            Files.createDirectory(destination.toPath())
            created = true
            val actual = hashSetOf<String>()
            val seen = hashSetOf<String>()
            var unpacked = 0L
            var metadata: ByteArray? = null
            archive.inputStream().use { file ->
                val authenticated = AuthenticatedInput(file, release)
                GzipCompressorInputStream(authenticated, true).use { gzip ->
                    val framed = StrictTarInput(gzip)
                    val tar = TarArchiveInputStream(framed)
                    while (true) {
                        val entry = tar.nextTarEntry ?: break
                        require(entry.isCheckSumOK && !entry.isSparse && (entry.isFile || entry.isDirectory) &&
                            !entry.isSymbolicLink && !entry.isLink
                        ) { "unsupported tar entry" }
                        val name = entry.name.let { if (entry.isDirectory) it.removeSuffix("/") else it }
                        require(safePath(name)) { "unsafe tar path" }
                        require(seen.add(name)) { "duplicate tar entry" }
                        require(name == "bundle.json" || name == "prefix" || name.startsWith("prefix/")) {
                            "unexpected tar path"
                        }
                        require(entry.size >= 0) { "negative tar size" }
                        if (entry.isDirectory) {
                            require(name != "bundle.json" && entry.size == 0L) { "invalid directory" }
                            Files.createDirectories(File(destination, name).toPath())
                        } else if (name == "bundle.json") {
                            require(entry.size in 1..MAX_BUNDLE) { "bundle metadata size limit" }
                            metadata = tar.readBytes()
                            require(metadata!!.size.toLong() == entry.size) { "truncated bundle metadata" }
                        } else {
                            require(name.startsWith("prefix/")) { "prefix must be a directory" }
                            require(entry.size <= MAX_UNPACKED - unpacked &&
                                entry.size <= release.unpackedBytes - unpacked
                            ) { "unpacked size limit" }
                            val relative = name.removePrefix("prefix/")
                            actual.add(relative)
                            val target = File(destination, name)
                            Files.createDirectories(target.parentFile.toPath())
                            Files.newOutputStream(target.toPath(), java.nio.file.StandardOpenOption.CREATE_NEW,
                                java.nio.file.StandardOpenOption.WRITE).use { output ->
                                val count = tar.copyTo(output)
                                require(count == entry.size) { "truncated tar file" }
                                unpacked += count
                            }
                        }
                    }
                    // Read through gzip trailers/concatenated members and authenticate every archive byte.
                    framed.copyTo(NullOutput)
                }
                authenticated.verify()
            }
            require(unpacked == release.unpackedBytes) { "unpacked byte count mismatch" }
            val bundle = NativeCatalogCodec.decodeBundle(requireNotNull(metadata) { "missing bundle.json" })
            NativeCatalogCodec.validateBundle(bundle, release)
            val expected = bundle.packages.values.flatMap { it.files }.toSet()
            require(actual == expected) { "archive files do not match manifest" }
            val component = bundle.components.keys.single()
            val binary = if (component == "apache2") "httpd" else component
            val executable = File(destination, "prefix/bin/$binary")
            require("bin/$binary" in actual) { "missing $binary executable" }
            validateElf(executable, release.arch)
            if (component == "pure-ftpd") {
                require("bin/pure-pw" in actual) { "missing pure-pw executable" }
                validateElf(File(destination, "prefix/bin/pure-pw"), release.arch)
            }
            if (component == "apache2") {
                require("etc/apache2/mime.types" in actual) { "missing Apache mime.types" }
                for (module in listOf("mpm_worker", "authz_core", "authz_host", "unixd", "log_config", "mime",
                    "dir", "autoindex", "headers", "setenvif", "filter", "reqtimeout", "proxy", "proxy_fcgi", "rewrite")) {
                    val path = "libexec/apache2/mod_$module.so"
                    require(path in actual) { "missing Apache module: $module" }
                    validateElf(File(destination, "prefix/$path"), release.arch)
                }
            }
            if (component == "php-fpm") {
                // The producer materializes safe aliases as regular ELF files; never accept links
                // or expose the coreutils dispatcher itself as an additional command.
                val commands = setOf("php", "php-fpm", "sh", "dash", "sed", "dirname", "uname",
                    "cat", "mkdir", "chmod").map { "bin/$it" }.toSet()
                require(actual.filter { it.startsWith("bin/") }.toSet() == commands) {
                    "PHP command set mismatch"
                }
                for (path in commands) validateElf(File(destination, "prefix/$path"), release.arch)
                for (extension in listOf("gd", "sodium")) {
                    val library = "lib/php/$extension.so"
                    val ini = "etc/php/conf.d/$extension.ini"
                    require(library in actual) { "missing PHP extension: $extension" }
                    validateElf(File(destination, "prefix/$library"), release.arch)
                    val config = File(destination, "prefix/$ini")
                    val content = "extension=$extension\n".toByteArray(Charsets.UTF_8)
                    require(ini in actual && config.length() == content.size.toLong() &&
                        config.readBytes().contentEquals(content)) {
                        "invalid PHP extension configuration: $extension"
                    }
                }
                for (path in listOf("etc/php-fpm.conf", "etc/php-fpm.d/www.conf")) {
                    require(path in actual) { "missing PHP-FPM configuration: $path" }
                }
            }
            for (path in actual) {
                if (path.startsWith("bin/")) {
                    require(File(destination, "prefix/$path").setExecutable(true, true)) {
                        "cannot set executable permission"
                    }
                }
            }
            return bundle
        } catch (error: Exception) {
            if (created) {
                try {
                    require(destination.deleteRecursively()) { "cannot clean extraction directory" }
                } catch (cleanup: Exception) {
                    error.addSuppressed(cleanup)
                }
            }
            if (error is IllegalArgumentException) throw error
            throw IllegalArgumentException("invalid native archive", error)
        }
    }

    private fun safePath(path: String) = path.isNotEmpty() && !path.startsWith('/') &&
        !path.contains('\\') && path.none { it.isISOControl() } &&
        path.split('/').all { it.isNotEmpty() && it != "." && it != ".." }

    internal fun validateElf(file: File, arch: String) {
        val (elfClass, machine) = when (arch) {
            "arm" -> 1 to 40
            "aarch64" -> 2 to 183
            "i686" -> 1 to 3
            "x86_64" -> 2 to 62
            else -> throw IllegalArgumentException("unsupported ELF architecture")
        }
        val header = ByteArray(if (elfClass == 1) 52 else 64)
        file.inputStream().use { input ->
            var offset = 0
            while (offset < header.size) {
                val read = input.read(header, offset, header.size - offset)
                require(read > 0) { "truncated ELF header" }
                offset += read
            }
        }
        require(header[0] == 0x7f.toByte() && header[1] == 'E'.code.toByte() &&
            header[2] == 'L'.code.toByte() && header[3] == 'F'.code.toByte() &&
            header[4].toInt() == elfClass && header[5].toInt() == 1 && header[6].toInt() == 1 &&
            ((header[18].toInt() and 255) or ((header[19].toInt() and 255) shl 8)) == machine
        ) { "ELF architecture mismatch" }
    }

    private object NullOutput : java.io.OutputStream() {
        override fun write(value: Int) = Unit
        override fun write(bytes: ByteArray, offset: Int, length: Int) = Unit
    }

    private class AuthenticatedInput(input: InputStream, private val release: NativeRelease) : FilterInputStream(input) {
        private val digest = MessageDigest.getInstance("SHA-256")
        private var count = 0L
        override fun skip(length: Long): Long = skipByReading(this, length)
        override fun read(): Int {
            val byte = `in`.read()
            if (byte >= 0) {
                digest.update(byte.toByte())
                count++
                require(count <= release.archiveBytes) { "archive size mismatch" }
            }
            return byte
        }
        override fun read(bytes: ByteArray, offset: Int, length: Int): Int {
            val read = `in`.read(bytes, offset, length)
            if (read > 0) {
                count += read
                require(count <= release.archiveBytes) { "archive size mismatch" }
                digest.update(bytes, offset, read)
            }
            return read
        }
        fun verify() {
            require(count == release.archiveBytes) { "archive size mismatch" }
            val hash = digest.digest().joinToString("") { "%02x".format(it.toInt() and 255) }
            require(hash == release.archiveSha256) { "archive SHA256 mismatch" }
        }
    }

    /** Validate raw headers too: Commons Compress otherwise hides PAX/GNU extension entries. */
    private class StrictTarInput(input: InputStream) : FilterInputStream(input) {
        private val header = ByteArray(512)
        private var position = 0
        private var bodyRemaining = 0L
        private var total = 0L
        private var entries = 0
        private var ended = false

        override fun skip(length: Long): Long = skipByReading(this, length)

        override fun read(): Int {
            val single = ByteArray(1)
            return if (read(single, 0, 1) < 0) -1 else single[0].toInt() and 255
        }

        override fun read(bytes: ByteArray, offset: Int, length: Int): Int {
            if (length == 0) return 0
            val read = `in`.read(bytes, offset, length)
            if (read < 0) {
                require(position == 0 && bodyRemaining == 0L && ended) { "truncated tar stream" }
                return -1
            }
            total += read
            require(total <= MAX_UNPACKED) { "decompressed stream size limit" }
            var cursor = offset
            val end = offset + read
            while (cursor < end) {
                if (ended) {
                    require((cursor until end).all { bytes[it] == 0.toByte() }) { "data after tar terminator" }
                    break
                } else if (bodyRemaining > 0) {
                    val consumed = minOf(bodyRemaining, (end - cursor).toLong()).toInt()
                    bodyRemaining -= consumed
                    cursor += consumed
                } else {
                    val consumed = minOf(header.size - position, end - cursor)
                    bytes.copyInto(header, position, cursor, cursor + consumed)
                    position += consumed
                    cursor += consumed
                    if (position == header.size) {
                        position = 0
                        validateHeader()
                    }
                }
            }
            return read
        }

        private fun validateHeader() {
            if (header.all { it == 0.toByte() }) {
                ended = true
                return
            }
            require(++entries <= MAX_ENTRIES) { "tar entry count limit" }
            val type = header[156].toInt()
            require(type == 0 || type == '0'.code || type == '5'.code) { "unsupported raw tar entry" }
            // Validate raw names as well; archive libraries can normalize leading slashes.
            fun field(offset: Int, length: Int): String {
                val end = (offset until offset + length).firstOrNull { header[it] == 0.toByte() } ?: (offset + length)
                return Charsets.UTF_8.newDecoder().decode(java.nio.ByteBuffer.wrap(header, offset, end - offset)).toString()
            }
            val rawName = field(0, 100)
            require(safePath(if (type == '5'.code) rawName.removeSuffix("/") else rawName)) { "unsafe raw tar name" }
            val rawPrefix = field(345, 155)
            require(rawPrefix.isEmpty() || safePath(rawPrefix)) { "unsafe raw tar prefix" }
            val size = TarUtils.parseOctalOrBinary(header, 124, 12)
            require(size in 0..MAX_UNPACKED) { "tar entry size limit" }
            bodyRemaining = ((size + 511) / 512) * 512
        }
    }

    private fun skipByReading(input: InputStream, length: Long): Long {
        if (length <= 0) return 0
        val buffer = ByteArray(minOf(length, 8192L).toInt())
        var remaining = length
        while (remaining > 0) {
            val read = input.read(buffer, 0, minOf(remaining, buffer.size.toLong()).toInt())
            if (read < 0) break
            remaining -= read
        }
        return length - remaining
    }
}
