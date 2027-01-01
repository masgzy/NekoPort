package io.github.masgzy.nekoport.runtime

import java.io.ByteArrayOutputStream
import java.io.File
import java.nio.file.Files
import java.security.MessageDigest
import java.util.zip.GZIPOutputStream
import kotlinx.serialization.encodeToString
import kotlinx.serialization.json.Json
import org.apache.commons.compress.archivers.tar.TarArchiveEntry
import org.apache.commons.compress.archivers.tar.TarConstants
import org.apache.commons.compress.archivers.tar.TarUtils
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder

class NativeArchiveTest {
    @get:Rule val temporary = TemporaryFolder()
    private val appId = "io.github.masgzy.nekoport"
    private val json = Json { encodeDefaults = true }

    private fun release(arch: String = "aarch64") = NativeRelease(
        id = "lighttpd-test", component = "lighttpd", branch = "1.4", upstreamVersion = "1.4.80",
        packageVersion = "1.4.80-1", applicationId = appId, arch = arch, minSdk = 26,
        prefix = "/data/data/$appId/files/runtime/usr", termuxCommit = "a".repeat(40),
        recipeSha256 = "b".repeat(64), supportStatus = "active", supportCheckedAt = "2027-01-01",
        verification = "verified", verifiedAt = "2027-01-01T00:00:00Z",
        archiveUrl = "https://github.com/masgzy/NekoPort/releases/download/runtime-test/test.tar.gz",
        archiveSha256 = "c".repeat(64), archiveBytes = 1, unpackedBytes = 1,
        components = mapOf("lighttpd" to "1.4.80-1"),
    )

    private fun bundle(release: NativeRelease = release(), files: List<String> = listOf("bin/lighttpd")) = NativeBundle(
        releaseId = release.id, applicationId = release.applicationId, arch = release.arch, prefix = release.prefix,
        termuxCommit = release.termuxCommit, recipeSha256 = release.recipeSha256, components = release.components,
        packages = mapOf("lighttpd" to NativeBundlePackage(release.packageVersion, emptyList(), files)),
    )

    private fun elf(arch: String = "aarch64"): ByteArray {
        val (klass, machine) = when (arch) {
            "arm" -> 1 to 40
            "aarch64" -> 2 to 183
            "i686" -> 1 to 3
            else -> 2 to 62
        }
        return ByteArray(if (klass == 1) 52 else 64).apply {
            this[0] = 0x7f; this[1] = 'E'.code.toByte(); this[2] = 'L'.code.toByte(); this[3] = 'F'.code.toByte()
            this[4] = klass.toByte(); this[5] = 1; this[6] = 1
            this[18] = machine.toByte(); this[19] = (machine shr 8).toByte()
        }
    }

    private data class Entry(
        val name: String,
        val data: ByteArray = byteArrayOf(),
        val type: Byte = TarConstants.LF_NORMAL,
        val declaredSize: Long = data.size.toLong(),
    )

    // Write raw names deliberately: archive writers can silently sanitize malicious paths.
    private fun tar(entries: List<Entry>, tail: ByteArray = ByteArray(1024)): ByteArray =
        ByteArrayOutputStream().apply {
            for (entry in entries) {
                val header = ByteArray(512)
                TarArchiveEntry("placeholder").apply { size = entry.declaredSize }.writeEntryHeader(header)
                header.fill(0, 0, 100)
                entry.name.toByteArray().copyInto(header, 0)
                header[156] = entry.type
                header.fill(' '.code.toByte(), 148, 156)
                TarUtils.formatCheckSumOctalBytes(TarUtils.computeCheckSum(header), header, 148, 8)
                write(header)
                write(entry.data)
                val padding = (512 - entry.data.size % 512) % 512
                write(ByteArray(padding))
            }
            write(tail)
        }.toByteArray()

    private fun entries(bundle: NativeBundle = bundle(), bytes: ByteArray = elf()) = listOf(
        Entry("bundle.json", json.encodeToString(bundle).toByteArray()),
        Entry("prefix/", type = TarConstants.LF_DIR),
        Entry("prefix/bin/", type = TarConstants.LF_DIR),
        Entry("prefix/bin/lighttpd", bytes),
    )

    private fun archive(raw: ByteArray): File = temporary.newFile().apply {
        outputStream().use { file -> GZIPOutputStream(file).use { it.write(raw) } }
    }

    private fun authenticated(file: File, release: NativeRelease = release(), unpacked: Long = elf().size.toLong()): NativeRelease {
        val hash = MessageDigest.getInstance("SHA-256").digest(file.readBytes())
            .joinToString("") { "%02x".format(it.toInt() and 255) }
        return release.copy(archiveBytes = file.length(), archiveSha256 = hash, unpackedBytes = unpacked)
    }

    private fun destination() = File(temporary.root, "output")

    private fun rejected(block: () -> Unit) {
        try {
            block()
            fail("Expected archive rejection")
        } catch (_: IllegalArgumentException) {
            // Expected trust-boundary failure.
        }
    }

    private fun rejectEntries(entries: List<Entry>, unpacked: Long = elf().size.toLong()) {
        val archive = archive(tar(entries))
        rejected { NativeArchive.extract(archive, destination(), authenticated(archive, unpacked = unpacked)) }
        assertFalse("failed extraction must be removed", destination().exists())
    }

    private val phpCommands = listOf("php", "php-fpm", "sh", "dash", "sed", "dirname", "uname",
        "cat", "mkdir", "chmod").map { "bin/$it" }

    private fun phpRelease(arch: String = "aarch64") = release(arch).copy(
        id = "php-fpm-test", component = "php-fpm", branch = "8.4", upstreamVersion = "8.4.16",
        packageVersion = "8.4.16-1", components = mapOf("php-fpm" to "8.4.16-1"),
        verification = "candidate", verifiedAt = null,
    )

    private fun phpPayload(arch: String = "aarch64"): Map<String, ByteArray> =
        phpCommands.associateWith { elf(arch) } + mapOf(
            "lib/php/gd.so" to elf(arch), "lib/php/sodium.so" to elf(arch),
            "etc/php/conf.d/gd.ini" to "extension=gd\n".toByteArray(),
            "etc/php/conf.d/sodium.ini" to "extension=sodium\n".toByteArray(),
            "etc/php-fpm.conf" to "include=etc/php-fpm.d/*.conf\n".toByteArray(),
            "etc/php-fpm.d/www.conf" to "[www]\nlisten=127.0.0.1:9000\n".toByteArray(),
        )

    private fun phpBundle(release: NativeRelease, payload: Map<String, ByteArray>): NativeBundle {
        val owners = payload.keys.groupBy { path ->
            when (path) {
                "bin/php" -> "php"
                "bin/php-fpm", "etc/php-fpm.conf", "etc/php-fpm.d/www.conf" -> "php-fpm"
                "lib/php/gd.so", "etc/php/conf.d/gd.ini" -> "php-gd"
                "lib/php/sodium.so", "etc/php/conf.d/sodium.ini" -> "php-sodium"
                "bin/sh", "bin/dash" -> "dash"
                "bin/sed" -> "sed"
                else -> "coreutils"
            }
        }
        return bundle(release).copy(packages =
            listOf("php", "php-fpm", "php-gd", "php-sodium", "dash", "sed", "coreutils").associateWith { name ->
                val version = if (name.startsWith("php")) release.packageVersion else "1.0-1"
                val depends = if (name == "php-fpm")
                    listOf("php", "php-gd", "php-sodium", "dash", "sed", "coreutils") else emptyList()
                NativeBundlePackage(version, depends, owners[name].orEmpty())
            })
    }

    private fun checkPhpPayload(payload: Map<String, ByteArray>, name: String, accepted: Boolean = false,
        arch: String = "aarch64") {
        val release = phpRelease(arch)
        val bundle = phpBundle(release, payload)
        val archive = archive(tar(listOf(Entry("bundle.json", json.encodeToString(bundle).toByteArray())) +
            payload.map { (path, data) -> Entry("prefix/$path", data) }))
        val authenticated = authenticated(archive, release, payload.values.sumOf { it.size.toLong() })
        val dest = File(temporary.root, name)
        if (accepted) {
            assertEquals(bundle, NativeArchive.extract(archive, dest, authenticated))
            for (path in phpCommands) {
                assertArrayEquals(payload.getValue(path), File(dest, "prefix/$path").readBytes())
                assertTrue("materialized command must be executable: $path", File(dest, "prefix/$path").canExecute())
                assertFalse(Files.isSymbolicLink(File(dest, "prefix/$path").toPath()))
            }
            assertFalse(File(dest, "prefix/bin/coreutils").exists())
        } else {
            rejected { NativeArchive.extract(archive, dest, authenticated) }
            assertFalse("failed extraction must be removed: $name", dest.exists())
        }
    }

    @Test fun extractsAllArchitecturesWithoutExecutingAndMarksBinFilesExecutable() {
        for (arch in listOf("arm", "aarch64", "i686", "x86_64")) {
            val release = release(arch)
            val binary = elf(arch)
            val helper = "not an executable script".toByteArray()
            val bundle = bundle(release, listOf("bin/lighttpd", "bin/helper", "share/test"))
            val entries = entries(bundle, binary) + listOf(Entry("prefix/bin/helper", helper), Entry("prefix/share/test", byteArrayOf(7)))
            val archive = archive(tar(entries))
            val dest = File(temporary.root, arch)
            assertEquals(bundle, NativeArchive.extract(archive, dest,
                authenticated(archive, release, (binary.size + helper.size + 1).toLong())))
            assertArrayEquals(binary, File(dest, "prefix/bin/lighttpd").readBytes())
            assertTrue(File(dest, "prefix/bin/lighttpd").canExecute())
            assertTrue(File(dest, "prefix/bin/helper").canExecute())
        }
    }

    @Test fun exactArchiveHashAndByteCountsAreRequiredBeforeCreation() {
        val archive = archive(tar(entries()))
        val release = authenticated(archive)
        for (bad in listOf(release.copy(archiveSha256 = "0".repeat(64)),
            release.copy(archiveBytes = release.archiveBytes + 1), release.copy(archiveBytes = release.archiveBytes - 1),
            release.copy(archiveBytes = 256L * 1024 * 1024 + 1),
            release.copy(unpackedBytes = 1024L * 1024 * 1024 + 1))) {
            rejected { NativeArchive.extract(archive, destination(), bad) }
            assertFalse(destination().exists())
        }
    }

    @Test fun pureFtpdRequiresBothDaemonAndValidPurePwElf() {
        val release = release().copy(id = "pure-ftpd-test", component = "pure-ftpd", branch = "1.0",
            upstreamVersion = "1.0.55", packageVersion = "1.0.55", components = mapOf("pure-ftpd" to "1.0.55"))
        for ((index, helper) in listOf(null, "not ELF".toByteArray(), elf("x86_64"), elf()).withIndex()) {
            val files = listOf("bin/pure-ftpd") + if (helper != null) listOf("bin/pure-pw") else emptyList()
            val bundle = bundle(release, files).copy(packages = mapOf(
                "pure-ftpd" to NativeBundlePackage("1.0.55", emptyList(), files)))
            val entries = listOf(Entry("bundle.json", json.encodeToString(bundle).toByteArray()),
                Entry("prefix/bin/pure-ftpd", elf())) +
                if (helper != null) listOf(Entry("prefix/bin/pure-pw", helper)) else emptyList()
            val archive = archive(tar(entries))
            val authenticated = authenticated(archive, release, (elf().size + (helper?.size ?: 0)).toLong())
            val dest = File(temporary.root, "ftp-$index")
            if (index < 3) {
                rejected { NativeArchive.extract(archive, dest, authenticated) }
                assertFalse(dest.exists())
            } else {
                assertEquals(bundle, NativeArchive.extract(archive, dest, authenticated))
                assertTrue(File(dest, "prefix/bin/pure-ftpd").canExecute())
                assertTrue(File(dest, "prefix/bin/pure-pw").canExecute())
            }
        }
    }

    @Test fun unsafePathsAndUnexpectedRootsAreRejected() {
        for (name in listOf("../escape", "/prefix/escape", "prefix/../escape", "prefix/./escape",
            "prefix//escape", "prefix/a\\b", "prefix/a\nb", "other/file", "bundle.json/child")) {
            rejectEntries(entries() + Entry(name))
            assertFalse(File(temporary.root, "escape").exists())
        }
    }

    @Test fun apacheRequiresMimeTypesAndEveryCorrectArchitectureModule() {
        val release = release().copy(id = "apache2-test", component = "apache2", branch = "2.4",
            upstreamVersion = "2.4.72", packageVersion = "1:2.4.72-1", components = mapOf("apache2" to "1:2.4.72-1"))
        val modules = listOf("mpm_worker", "authz_core", "authz_host", "unixd", "log_config", "mime", "dir",
            "autoindex", "headers", "setenvif", "filter", "reqtimeout", "proxy", "proxy_fcgi", "rewrite")
        for (mode in 0..3) {
            val payload = linkedMapOf("bin/httpd" to elf())
            if (mode != 2) payload["etc/apache2/mime.types"] = "text/html html".toByteArray()
            for (module in modules) {
                if (mode == 0 && module == "rewrite") continue
                payload["libexec/apache2/mod_$module.so"] = if (mode == 1 && module == "rewrite") elf("arm") else elf()
            }
            val bundle = bundle(release, payload.keys.toList()).copy(packages = mapOf(
                "apache2" to NativeBundlePackage("1:2.4.72-1", emptyList(), payload.keys.toList())))
            val entries = listOf(Entry("bundle.json", json.encodeToString(bundle).toByteArray())) +
                payload.map { (path, data) -> Entry("prefix/$path", data) }
            val archive = archive(tar(entries))
            val authenticated = authenticated(archive, release, payload.values.sumOf { it.size.toLong() })
            val dest = File(temporary.root, "apache-$mode")
            if (mode < 3) {
                rejected { NativeArchive.extract(archive, dest, authenticated) }
                assertFalse(dest.exists())
            } else {
                assertEquals(bundle, NativeArchive.extract(archive, dest, authenticated))
                assertTrue(File(dest, "prefix/bin/httpd").canExecute())
            }
        }
    }

    @Test fun linksDevicesFifosSparseAndHiddenExtensionHeadersAreRejected() {
        for (type in listOf('1', '2', '3', '4', '6', 'S', 'x', 'g', 'L', 'K')) {
            rejectEntries(entries() + Entry("prefix/evil", type = type.code.toByte()))
        }
    }

    @Test fun phpFpmAcceptsOnlyTheCompleteMaterializedProfileOnEveryArchitecture() {
        for (arch in listOf("arm", "aarch64", "i686", "x86_64")) {
            checkPhpPayload(phpPayload(arch), "php-$arch", accepted = true, arch = arch)
        }
    }

    @Test fun phpFpmRequiresShellEveryAliasExtensionIniAndFpmConfiguration() {
        for ((index, path) in phpPayload().keys.withIndex()) {
            checkPhpPayload(phpPayload() - path, "php-missing-$index")
        }
    }

    @Test fun phpFpmValidatesEveryCommandAndExtensionAsCorrectArchitectureElf() {
        val binaries = phpCommands + listOf("lib/php/gd.so", "lib/php/sodium.so")
        for ((index, path) in binaries.withIndex()) {
            checkPhpPayload(phpPayload() + (path to elf("x86_64")), "php-abi-$index")
            checkPhpPayload(phpPayload() + (path to "not an ELF binary".toByteArray()), "php-not-elf-$index")
        }
    }

    @Test fun phpFpmExtensionIniContentsMustMatchExactly() {
        for (extension in listOf("gd", "sodium")) {
            val contents = listOf("", "extension=$extension", "extension=$extension\r\n",
                " extension=$extension\n", "extension=$extension\n\n", "extension=other\n",
                "extension=$extension.so\n", "\uFEFFextension=$extension\n")
            for ((index, content) in contents.withIndex()) {
                checkPhpPayload(phpPayload() + ("etc/php/conf.d/$extension.ini" to content.toByteArray()),
                    "php-ini-$extension-$index")
            }
        }
    }

    @Test fun phpFpmRejectsAdditionalBinFilesIncludingCoreutilsDispatcher() {
        for ((index, path) in listOf("bin/coreutils", "bin/helper", "bin/nested/command").withIndex()) {
            checkPhpPayload(phpPayload() + (path to elf()), "php-extra-bin-$index")
        }
    }

    @Test fun duplicateFilesDirectoriesAndBundleMetadataAreRejected() {
        val good = entries()
        rejectEntries(good + good[0])
        rejectEntries(good + good[1])
        rejectEntries(good + good.last())
        rejectEntries(good + Entry("prefix/bin", type = TarConstants.LF_DIR))
    }

    @Test fun manifestMustEqualTheCompleteRegularFileSet() {
        rejectEntries(entries() + Entry("prefix/unlisted", byteArrayOf(1)), elf().size + 1L)
        rejectEntries(entries(bundle(files = listOf("bin/lighttpd", "missing")) ))
        rejectEntries(entries().filterNot { it.name == "prefix/bin/lighttpd" })
        rejectEntries(entries(bundle(files = listOf("not-lighttpd"))).dropLast(1) + Entry("prefix/not-lighttpd", elf()))
    }

    @Test fun bundleIdentityDependenciesAndMetadataLimitsAreEnforced() {
        rejectEntries(entries(bundle().copy(releaseId = "different")))
        val pkg = bundle().packages.getValue("lighttpd").copy(depends = listOf("missing (>= 1)"))
        rejectEntries(entries(bundle().copy(packages = mapOf("lighttpd" to pkg))))
        rejectEntries(entries().drop(1))
        rejectEntries(listOf(Entry("bundle.json", ByteArray(2 * 1024 * 1024 + 1))) + entries().drop(1))
        rejectEntries(listOf(Entry("bundle.json", "not json".toByteArray())) + entries().drop(1))
    }

    @Test fun unpackedBytesCountsOnlyPrefixFilesAndMustMatchExactly() {
        rejectEntries(entries(), elf().size - 1L)
        rejectEntries(entries(), elf().size + 1L)
        rejectEntries(entries() + Entry("prefix/huge", declaredSize = 1024L * 1024 * 1024 + 1))
    }

    @Test fun elfMagicClassEndiannessMachineVersionAndTruncationAreChecked() {
        for ((index, value) in listOf(0 to 0, 4 to 1, 5 to 2, 6 to 0, 18 to 62, 19 to 1)) {
            val invalid = elf().apply { this[index] = value.toByte() }
            rejectEntries(entries(bytes = invalid))
        }
        rejectEntries(entries(bytes = elf().copyOf(20)), 20)
    }

    @Test fun existingDestinationIsNeverModifiedOrDeleted() {
        val dest = temporary.newFolder("output")
        val sentinel = File(dest, "keep").apply { writeText("untouched") }
        val archive = archive(tar(entries()))
        rejected { NativeArchive.extract(archive, dest, authenticated(archive)) }
        assertEquals("untouched", sentinel.readText())
    }

    @Test fun destinationSymlinkAndMissingParentAreRejectedWithoutTouchingOthers() {
        val other = temporary.newFolder("other")
        val sentinel = File(other, "keep").apply { writeText("untouched") }
        val archive = archive(tar(entries()))
        Files.createSymbolicLink(destination().toPath(), other.toPath())
        rejected { NativeArchive.extract(archive, destination(), authenticated(archive)) }
        assertTrue(Files.isSymbolicLink(destination().toPath()))
        assertEquals("untouched", sentinel.readText())
        val missingParent = File(temporary.root, "missing/child")
        rejected { NativeArchive.extract(archive, missingParent, authenticated(archive)) }
        assertFalse(missingParent.parentFile.exists())
    }

    @Test fun truncatedAndTrailingTarDataOrCorruptGzipAreRejectedAndCleaned() {
        val valid = tar(entries())
        val bad = listOf(valid.copyOf(valid.size - 1025), tar(entries(), ByteArray(1024) + byteArrayOf(1)))
        for (raw in bad) {
            val archive = archive(raw)
            rejected { NativeArchive.extract(archive, destination(), authenticated(archive)) }
            assertFalse(destination().exists())
        }
        val archive = archive(valid)
        val bytes = archive.readBytes().apply { this[size - 8] = (this[size - 8].toInt() xor 1).toByte() }
        archive.writeBytes(bytes)
        rejected { NativeArchive.extract(archive, destination(), authenticated(archive)) }
        assertFalse(destination().exists())
    }
}
