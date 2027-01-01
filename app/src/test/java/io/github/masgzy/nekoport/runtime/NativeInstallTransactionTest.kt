package io.github.masgzy.nekoport.runtime

import java.io.File
import java.security.MessageDigest
import java.util.zip.GZIPOutputStream
import kotlinx.serialization.encodeToString
import kotlinx.serialization.json.Json
import org.apache.commons.compress.archivers.tar.TarArchiveEntry
import org.apache.commons.compress.archivers.tar.TarArchiveOutputStream
import org.junit.Assert.*
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder

/** Real archive extraction and real renames, without bypassing production Context/prefix checks. */
class NativeInstallTransactionTest {
    @get:Rule val temporary = TemporaryFolder()
    private val json = Json { encodeDefaults = true }

    private data class Fixture(val archive: File, val release: NativeRelease, val bundle: NativeBundle, val executable: ByteArray)

    private fun fixture(): Fixture {
        val appId = "io.github.masgzy.nekoport"
        val initial = NativeRelease(
            id = "lighttpd-transaction-test", component = "lighttpd", branch = "1.4", upstreamVersion = "1.4.80",
            packageVersion = "1.4.80-1", applicationId = appId, arch = "aarch64", minSdk = 26,
            prefix = "/data/data/$appId/files/runtime/usr", termuxCommit = "a".repeat(40),
            recipeSha256 = "b".repeat(64), supportStatus = "active", supportCheckedAt = "2027-01-01",
            verification = "verified", verifiedAt = "2027-01-01T00:00:00Z",
            archiveUrl = "https://github.com/masgzy/NekoPort/releases/download/runtime-test/test.tar.gz",
            archiveSha256 = "c".repeat(64), archiveBytes = 1, unpackedBytes = 64,
            components = mapOf("lighttpd" to "1.4.80-1"),
        )
        val bundle = NativeBundle(
            releaseId = initial.id, applicationId = appId, arch = initial.arch, prefix = initial.prefix,
            termuxCommit = initial.termuxCommit, recipeSha256 = initial.recipeSha256, components = initial.components,
            packages = mapOf("lighttpd" to NativeBundlePackage(initial.packageVersion, emptyList(), listOf("bin/lighttpd"))),
        )
        val executable = ByteArray(64).apply {
            this[0] = 0x7f; this[1] = 69; this[2] = 76; this[3] = 70
            this[4] = 2; this[5] = 1; this[6] = 1; this[18] = 183.toByte()
        }
        val archive = temporary.newFile()
        TarArchiveOutputStream(GZIPOutputStream(archive.outputStream())).use { tar ->
            for ((name, bytes) in listOf(
                "bundle.json" to json.encodeToString(bundle).toByteArray(Charsets.UTF_8),
                "prefix/bin/lighttpd" to executable,
            )) {
                tar.putArchiveEntry(TarArchiveEntry(name).apply { size = bytes.size.toLong() })
                tar.write(bytes)
                tar.closeArchiveEntry()
            }
            tar.finish()
        }
        val hash = MessageDigest.getInstance("SHA-256").digest(archive.readBytes())
            .joinToString("") { "%02x".format(it.toInt() and 255) }
        return Fixture(archive, initial.copy(archiveSha256 = hash, archiveBytes = archive.length()), bundle, executable)
    }

    private fun root() = File(temporary.root, "runtime")

    private fun configuration(): Map<File, String> = mapOf(
        File(root(), "etc/lighttpd.conf") to "user configuration",
        File(root(), "mariadb/data/user.db") to "user database",
    ).also { files -> files.forEach { (file, content) -> file.parentFile!!.mkdirs(); file.writeText(content) } }

    private fun assertConfiguration(expected: Map<File, String>) = expected.forEach { (file, content) ->
        assertEquals("Existing user data must not change", content, file.readText())
    }

    private fun assertNoTransactionArtifacts() {
        for (name in listOf("usr", "native-state.json", "native-state.json.tmp", "native-staging", "native-journal.json")) {
            assertFalse("Unexpected transaction residue: $name", File(root(), name).exists())
        }
    }

    @Test fun successfulFirstInstallCommitsCompletePrefixAndStateWithoutTouchingConfiguration() {
        val fixture = fixture()
        val configuration = configuration()
        assertEquals(fixture.bundle, NativeRuntime.installInto(root(), fixture.archive, fixture.release))
        assertArrayEquals(fixture.executable, File(root(), "usr/bin/lighttpd").readBytes())
        assertTrue(File(root(), "usr/bin/lighttpd").canExecute())
        val state = json.decodeFromString(NativeRuntime.State.serializer(), File(root(), "native-state.json").readText())
        assertEquals(fixture.release, state.release)
        assertEquals(fixture.bundle, state.bundle)
        assertEquals(1, state.schemaVersion)
        assertNotNull(java.time.Instant.parse(state.installedAt))
        for (name in listOf("native-state.json.tmp", "native-staging", "native-journal.json")) {
            assertFalse(File(root(), name).exists())
        }
        assertConfiguration(configuration)
        assertTrue(fixture.archive.isFile)
    }

    @Test fun invalidHashRollsBackOnlyOwnedPathsAndPreservesConfigurationAndArchive() {
        val fixture = fixture()
        val configuration = configuration()
        val originalArchive = fixture.archive.readBytes()
        assertThrows(IllegalArgumentException::class.java) {
            NativeRuntime.installInto(root(), fixture.archive, fixture.release.copy(archiveSha256 = "0".repeat(64)))
        }
        assertNoTransactionArtifacts()
        assertConfiguration(configuration)
        assertArrayEquals(originalArchive, fixture.archive.readBytes())
    }

    @Test fun failedStateCommitRollsBackAlreadyActivatedPrefixAndPreservesConfiguration() {
        val fixture = fixture()
        val configuration = configuration()
        var sawActivatedPrefix = false
        assertThrows(IllegalStateException::class.java) {
            NativeRuntime.installInto(root(), fixture.archive, fixture.release) { source, destination ->
                if (destination.name == "native-state.json") {
                    sawActivatedPrefix = File(root(), "usr/bin/lighttpd").isFile
                    assertTrue(File(root(), "native-state.json.tmp").isFile)
                    false
                } else source.renameTo(destination)
            }
        }
        assertTrue("Failure must occur after prefix activation, not during extraction", sawActivatedPrefix)
        assertNoTransactionArtifacts()
        assertConfiguration(configuration)
    }

    @Test fun failedPrefixActivationCleansStagingAndPendingState() {
        val fixture = fixture()
        val configuration = configuration()
        assertThrows(IllegalStateException::class.java) {
            NativeRuntime.installInto(root(), fixture.archive, fixture.release) { _, _ -> false }
        }
        assertNoTransactionArtifacts()
        assertConfiguration(configuration)
    }

    @Test fun legacyStateOrEvenEmptyPrefixIsNeverModifiedOnRefusal() {
        val fixture = fixture()
        val configuration = configuration()
        val manifest = File(root(), "installed.json").apply { writeText("legacy manifest") }
        assertThrows(IllegalStateException::class.java) {
            NativeRuntime.installInto(root(), fixture.archive, fixture.release)
        }
        assertEquals("legacy manifest", manifest.readText())
        assertNoTransactionArtifacts()
        assertTrue(manifest.delete())
        val prefix = File(root(), "prefix").apply { mkdirs() }
        assertThrows(IllegalStateException::class.java) {
            NativeRuntime.installInto(root(), fixture.archive, fixture.release)
        }
        assertTrue(prefix.isDirectory)
        assertTrue(prefix.listFiles()!!.isEmpty())
        assertNoTransactionArtifacts()
        assertConfiguration(configuration)
    }

    @Test fun failedFirstInstallRemovesOnlyTheNewEmptyRuntimeRoot() {
        val fixture = fixture()
        val sibling = File(temporary.root, "config.json").apply { writeText("outside runtime") }
        assertFalse(root().exists())
        assertThrows(IllegalArgumentException::class.java) {
            NativeRuntime.installInto(root(), fixture.archive, fixture.release.copy(archiveSha256 = "0".repeat(64)))
        }
        assertFalse(root().exists())
        assertEquals("outside runtime", sibling.readText())
        assertTrue(fixture.archive.isFile)
    }

    @Test fun committedInstallCannotBeUpdatedOrReplaced() {
        val fixture = fixture()
        NativeRuntime.installInto(root(), fixture.archive, fixture.release)
        val state = File(root(), "native-state.json").readBytes()
        assertThrows(IllegalStateException::class.java) {
            NativeRuntime.installInto(root(), fixture.archive, fixture.release)
        }
        assertArrayEquals(state, File(root(), "native-state.json").readBytes())
        assertArrayEquals(fixture.executable, File(root(), "usr/bin/lighttpd").readBytes())
    }
}
