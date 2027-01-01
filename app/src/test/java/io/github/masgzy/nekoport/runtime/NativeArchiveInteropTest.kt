package io.github.masgzy.nekoport.runtime

import java.io.File
import java.net.URI
import java.security.KeyPairGenerator
import java.security.Signature
import java.time.Instant
import java.util.Base64
import kotlinx.serialization.encodeToString
import kotlinx.serialization.json.Json
import org.junit.Assert.*
import org.junit.Assume.assumeTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder

/** Optional offline contract smoke: the Python producer's actual output, without metadata rewriting.
 * Generate with scripts/native/test_native.py --write-smoke-fixture DIR, then set
 * NEKOPORT_NATIVE_FIXTURE=DIR when running JUnit. Synthetic fixture, not a native build.
 * NEKOPORT_NATIVE_FIXTURE_PATHS accepts multiple platform-path-separated directories.
 */
class NativeArchiveInteropTest {
    @get:Rule val temporary = TemporaryFolder()

    @Test fun pythonProducerOutputPassesTheActualConsumerBoundary() {
        val paths = System.getenv("NEKOPORT_NATIVE_FIXTURE_PATHS")
            ?.takeIf { it.isNotBlank() }?.split(File.pathSeparatorChar)
            ?: listOfNotNull(System.getenv("NEKOPORT_NATIVE_FIXTURE"))
        assumeTrue("Optional Python producer fixture was not requested", paths.any { it.isNotBlank() })
        paths.forEachIndexed { index, path -> checkFixture(File(path), index) }
    }

    private fun checkFixture(directory: File, index: Int) {
        val raw = File(directory, "catalog-fragment.json").readBytes()
        val catalog = Json.decodeFromString(NativeCatalog.serializer(), raw.toString(Charsets.UTF_8))
        val key = KeyPairGenerator.getInstance("RSA").apply { initialize(3072) }.generateKeyPair()
        val signer = Signature.getInstance("SHA256withRSA").apply { initSign(key.private); update(raw) }
        val envelope = Json.encodeToString(mapOf("keyId" to "test-only",
            "signature" to Base64.getEncoder().encodeToString(signer.sign()))).toByteArray()
        val verified = NativeCatalogCodec.verify(raw, envelope,
            mapOf("test-only" to Base64.getEncoder().encodeToString(key.public.encoded)), 0,
            Instant.parse(catalog.generatedAt))
        val release = verified.releases.single()
        assertEquals("candidate", release.verification)
        assertFalse(NativeCatalogCodec.installable(release, release.applicationId, release.arch, 28,
            Instant.parse(catalog.generatedAt)))
        val archive = File(directory, URI(release.archiveUrl).path.substringAfterLast('/'))
        val destination = File(temporary.root, "extracted-$index")
        val bundle = NativeArchive.extract(archive, destination, release)
        assertEquals(release.id, bundle.releaseId)
        val binary = if (release.component == "apache2") "httpd" else release.component
        assertTrue(File(destination, "prefix/bin/$binary").canExecute())
        if (release.component == "pure-ftpd") {
            assertTrue(File(destination, "prefix/bin/pure-pw").canExecute())
        }
        if (release.component == "php-fpm") {
            val roots = setOf("php", "php-fpm", "php-gd", "php-sodium", "dash", "sed", "coreutils")
            assertTrue(bundle.packages.keys.containsAll(roots))
            assertEquals(mapOf("php-fpm" to release.packageVersion), bundle.components)
            for (root in listOf("php", "php-fpm", "php-gd", "php-sodium")) {
                assertEquals(release.packageVersion, bundle.packages.getValue(root).version)
            }
            val commands = setOf("php", "php-fpm", "sh", "dash", "sed", "dirname", "uname",
                "cat", "mkdir", "chmod").map { "bin/$it" }.toSet()
            assertEquals(commands, bundle.packages.values.flatMap { it.files }.filter { it.startsWith("bin/") }.toSet())
            for (path in commands) {
                val file = File(destination, "prefix/$path")
                assertTrue(file.canExecute())
                assertFalse(java.nio.file.Files.isSymbolicLink(file.toPath()))
                NativeArchive.validateElf(file, release.arch)
            }
            assertFalse(File(destination, "prefix/bin/coreutils").exists())
            for (extension in listOf("gd", "sodium")) {
                NativeArchive.validateElf(File(destination, "prefix/lib/php/$extension.so"), release.arch)
                assertArrayEquals("extension=$extension\n".toByteArray(Charsets.UTF_8),
                    File(destination, "prefix/etc/php/conf.d/$extension.ini").readBytes())
            }
            assertTrue(File(destination, "prefix/etc/php-fpm.conf").isFile)
            assertTrue(File(destination, "prefix/etc/php-fpm.d/www.conf").isFile)
        }
        assertTrue(bundle.packages.values.flatMap { it.files }.none { it.startsWith("prefix/") })
    }
}
