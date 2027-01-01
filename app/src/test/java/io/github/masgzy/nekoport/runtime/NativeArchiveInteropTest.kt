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
 */
class NativeArchiveInteropTest {
    @get:Rule val temporary = TemporaryFolder()

    @Test fun pythonProducerOutputPassesTheActualConsumerBoundary() {
        val path = System.getenv("NEKOPORT_NATIVE_FIXTURE")
        assumeTrue("Optional Python producer fixture was not requested", !path.isNullOrBlank())
        val directory = File(path!!)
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
        val destination = File(temporary.root, "extracted")
        val bundle = NativeArchive.extract(archive, destination, release)
        assertEquals(release.id, bundle.releaseId)
        assertTrue(File(destination, "prefix/bin/${release.component}").canExecute())
        assertTrue(bundle.packages.values.flatMap { it.files }.none { it.startsWith("prefix/") })
    }
}
