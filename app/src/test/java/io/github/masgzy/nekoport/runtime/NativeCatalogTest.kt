package io.github.masgzy.nekoport.runtime

import java.security.KeyPair
import java.security.KeyPairGenerator
import java.security.Signature
import java.time.Instant
import java.util.Base64
import kotlinx.serialization.encodeToString
import kotlinx.serialization.json.Json
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Test

class NativeCatalogTest {
    private val now = Instant.parse("2027-01-01T12:00:00Z")
    private val appId = "io.github.masgzy.nekoport"
    private val json = Json { encodeDefaults = true }

    private fun release() = NativeRelease(
        id = "lighttpd-1.4-arm64-r1",
        component = "lighttpd",
        branch = "1.4",
        upstreamVersion = "1.4.80",
        packageVersion = "1.4.80-1",
        applicationId = appId,
        arch = "aarch64",
        minSdk = 26,
        prefix = "/data/data/$appId/files/runtime/usr",
        termuxCommit = "a".repeat(40),
        recipeSha256 = "b".repeat(64),
        supportStatus = "active",
        supportCheckedAt = "2027-01-01",
        supportUntil = "2027-12-31",
        verification = "verified",
        verifiedAt = "2027-01-01T11:00:00Z",
        archiveUrl = "https://github.com/masgzy/NekoPort/releases/download/runtime-test-1/lighttpd-aarch64.tar.gz",
        archiveSha256 = "c".repeat(64),
        archiveBytes = 100,
        unpackedBytes = 200,
        components = mapOf("lighttpd" to "1.4.80-1"),
    )

    private fun catalog(releases: List<NativeRelease> = listOf(release())) = NativeCatalog(
        revision = 12,
        generatedAt = "2027-01-01T11:00:00Z",
        expiresAt = "2027-01-15T11:00:00Z",
        releases = releases,
    )

    private fun bundle() = NativeBundle(
        releaseId = release().id,
        applicationId = appId,
        arch = "aarch64",
        prefix = release().prefix,
        termuxCommit = release().termuxCommit,
        recipeSha256 = release().recipeSha256,
        components = release().components,
        packages = mapOf(
            "lighttpd" to NativeBundlePackage("1.4.80-1", listOf("libtest (>= 1.0)"), listOf("bin/lighttpd")),
            "libtest" to NativeBundlePackage("1.0-1", emptyList(), listOf("lib/libtest.so")),
        ),
    )

    private fun phpRelease() = release().copy(
        id = "php-fpm-8.4-arm64-candidate", component = "php-fpm", branch = "8.4",
        upstreamVersion = "8.4.16", packageVersion = "8.4.16-1",
        components = mapOf("php-fpm" to "8.4.16-1"), verification = "candidate", verifiedAt = null,
    )

    private fun phpBundle(): NativeBundle {
        val release = phpRelease()
        val version = release.packageVersion
        return bundle().copy(
            releaseId = release.id, components = release.components,
            packages = mapOf(
                "php-fpm" to NativeBundlePackage(version,
                    listOf("php (= $version)", "php-gd (= $version)", "php-sodium (= $version)",
                        "dash", "sed", "coreutils"), listOf("bin/php-fpm")),
                "php" to NativeBundlePackage(version, listOf("libtest (>= 1.0)"), listOf("bin/php")),
                "php-gd" to NativeBundlePackage(version, listOf("php (= $version)"), listOf("lib/php/gd.so")),
                "php-sodium" to NativeBundlePackage(version, listOf("php (= $version)"), listOf("lib/php/sodium.so")),
                "dash" to NativeBundlePackage("1:0.5.12-3", emptyList(), listOf("bin/dash", "bin/sh")),
                "sed" to NativeBundlePackage("4.9-1", emptyList(), listOf("bin/sed")),
                "coreutils" to NativeBundlePackage("9.5-2", emptyList(), listOf("bin/dirname")),
                "libtest" to NativeBundlePackage("1.0-1", emptyList(), listOf("lib/libtest.so")),
            ),
        )
    }

    private fun bytes(catalog: NativeCatalog) = json.encodeToString(catalog).toByteArray(Charsets.UTF_8)

    private fun signature(raw: ByteArray, key: KeyPair = signingKey): ByteArray {
        val signer = Signature.getInstance("SHA256withRSA")
        signer.initSign(key.private)
        signer.update(raw)
        return json.encodeToString(
            mapOf("keyId" to "test", "signature" to Base64.getEncoder().encodeToString(signer.sign())),
        ).toByteArray(Charsets.UTF_8)
    }

    private fun verify(catalog: NativeCatalog, minimumRevision: Long = 0): NativeCatalog {
        val raw = bytes(catalog)
        return NativeCatalogCodec.verify(raw, signature(raw), trustedKeys, minimumRevision, now)
    }

    private inline fun rejected(block: () -> Unit) {
        try {
            block()
            fail("Expected IllegalArgumentException")
        } catch (_: IllegalArgumentException) {
            // This is the public validation failure contract, including malformed dependencies.
        }
    }

    private fun installable(release: NativeRelease) =
        NativeCatalogCodec.installable(release, appId, "aarch64", 26, now)

    @Test fun validSignedCatalogAndEmptyCatalog() {
        assertEquals(catalog(), verify(catalog(), minimumRevision = 12))
        assertTrue(verify(catalog(emptyList())).releases.isEmpty())
        assertTrue(installable(release()))
    }

    @Test fun signatureCoversExactRawBytes() {
        val raw = bytes(catalog())
        val sig = signature(raw)
        rejected { NativeCatalogCodec.verify(raw + byteArrayOf(32), sig, trustedKeys, 0, now) }
        rejected { NativeCatalogCodec.verify(raw, sig, emptyMap(), 0, now) }
        rejected { NativeCatalogCodec.verify(raw, "{}".toByteArray(), trustedKeys, 0, now) }
    }

    @Test fun invalidSignatureAndSmallRsaKeyRejected() {
        val raw = bytes(catalog())
        val bad = "{\"keyId\":\"test\",\"signature\":\"AA==\"}".toByteArray()
        rejected { NativeCatalogCodec.verify(raw, bad, trustedKeys, 0, now) }
        val smallKey = KeyPairGenerator.getInstance("RSA").apply { initialize(2048) }.generateKeyPair()
        val keys = mapOf("test" to Base64.getEncoder().encodeToString(smallKey.public.encoded))
        rejected { NativeCatalogCodec.verify(raw, signature(raw, smallKey), keys, 0, now) }
    }

    @Test fun unknownFieldsAndInvalidUtf8RejectedEvenWithValidSignature() {
        val unknown = "{\"extra\":true,".toByteArray() + bytes(catalog()).drop(1).toByteArray()
        rejected { NativeCatalogCodec.verify(unknown, signature(unknown), trustedKeys, 0, now) }
        val invalidUtf8 = byteArrayOf(0xc3.toByte(), 0x28)
        rejected { NativeCatalogCodec.verify(invalidUtf8, signature(invalidUtf8), trustedKeys, 0, now) }
    }

    @Test fun catalogSizeAndSignatureSizeBounded() {
        val raw = bytes(catalog())
        rejected { NativeCatalogCodec.verify(ByteArray(1024 * 1024 + 1), signature(raw), trustedKeys, 0, now) }
        rejected { NativeCatalogCodec.verify(raw, ByteArray(16 * 1024 + 1), trustedKeys, 0, now) }
        rejected { NativeCatalogCodec.decodeBundle(ByteArray(2 * 1024 * 1024 + 1)) }
    }

    @Test fun catalogExpirationGenerationAndRollback() {
        rejected { verify(catalog(), minimumRevision = 13) }
        rejected { verify(catalog().copy(revision = -1)) }
        rejected { verify(catalog().copy(schemaVersion = 2)) }
        rejected { verify(catalog().copy(expiresAt = now.toString())) }
        rejected { verify(catalog().copy(generatedAt = "2027-01-01T12:05:01Z")) }
        rejected { verify(catalog().copy(expiresAt = "2027-02-01T11:00:00Z")) }
        rejected { verify(catalog().copy(generatedAt = "not-a-time")) }
        rejected { verify(catalog().copy(expiresAt = catalog().generatedAt)) }
        verify(catalog().copy(generatedAt = "2027-01-01T12:05:00Z"))
    }

    @Test fun duplicateIdsAndVerifiedBranchTargetsRejected() {
        rejected { verify(catalog(listOf(release(), release()))) }
        rejected { verify(catalog(listOf(release(), release().copy(id = "other-release")))) }
        verify(catalog(listOf(release(), release().copy(id = "candidate", verification = "candidate", verifiedAt = null))))
        verify(catalog(listOf(release(), release().copy(id = "other-branch", branch = "1.5"))))
    }

    @Test fun archiveUrlAllowlistIsExact() {
        val root = "https://github.com/masgzy/NekoPort/releases/download/"
        val badUrls = listOf(
            release().archiveUrl.replace("https:", "http:"),
            release().archiveUrl.replace("github.com", "github.com.evil.test"),
            release().archiveUrl.replace("github.com", "user@github.com"),
            release().archiveUrl.replace("github.com", "github.com:443"),
            release().archiveUrl + "?download=1",
            release().archiveUrl + "#fragment",
            root + "runtime-test/a%2etar.gz",
            root + "runtime-test/../a.tar.gz",
            root + "runtime-test/.hidden",
            root + "not-runtime/a.tar.gz",
            root + "runtime-test/sub/a.tar.gz",
            release().archiveUrl.replace("/masgzy/", "/other/"),
        )
        badUrls.forEach { url -> rejected { verify(catalog(listOf(release().copy(archiveUrl = url)))) } }
    }

    @Test fun targetPrefixVersionAndProvenanceChecks() {
        val bad = listOf(
            release().copy(component = "nginx"),
            release().copy(arch = "arm64-v8a"),
            release().copy(applicationId = "com.termux"),
            release().copy(prefix = "/data/data/$appId/files/runtime/prefix"),
            release().copy(branch = "../1.4"),
            release().copy(packageVersion = "bad"),
            release().copy(upstreamVersion = "bad"),
            release().copy(recipeSha256 = "B".repeat(64)),
            release().copy(archiveSha256 = "f".repeat(63)),
            release().copy(termuxCommit = "short"),
            release().copy(archiveBytes = 0),
            release().copy(unpackedBytes = -1),
            release().copy(minSdk = 25),
            release().copy(components = mapOf("lighttpd" to "1.4.79")),
        )
        bad.forEach { item -> rejected { verify(catalog(listOf(item))) } }
        val ci = release().copy(applicationId = "$appId.ci", prefix = "/data/data/$appId.ci/files/runtime/usr")
        verify(catalog(listOf(ci)))
        assertFalse(installable(ci))
        assertTrue(NativeCatalogCodec.installable(ci, "$appId.ci", "aarch64", 26, now))
    }

    @Test fun deviceAbiAndApiMustMatch() {
        assertFalse(NativeCatalogCodec.installable(release(), appId, "arm", 26, now))
        assertFalse(NativeCatalogCodec.installable(release(), appId, "aarch64", 25, now))
        assertTrue(NativeCatalogCodec.installable(release(), appId, "aarch64", 35, now))
        listOf("arm", "x86_64", "i686").forEach { arch -> verify(catalog(listOf(release().copy(arch = arch)))) }
    }

    @Test fun supportAndVerificationDetermineInstallabilityNotDisplay() {
        val displayOnly = listOf(
            release().copy(supportStatus = "eol"),
            release().copy(supportCheckedAt = "2026-10-02"),
            release().copy(supportUntil = "2026-12-31"),
            release().copy(verification = "candidate", verifiedAt = null),
        )
        displayOnly.forEach { item ->
            verify(catalog(listOf(item)))
            assertFalse(installable(item))
        }
        assertTrue(installable(release().copy(supportStatus = "security", supportUntil = null)))
        assertTrue(installable(release().copy(supportCheckedAt = "2026-10-03")))
        assertTrue(installable(release().copy(supportUntil = "2027-01-01")))
        assertFalse(NativeCatalogCodec.installable(release().copy(supportUntil = "2027-01-01"), appId, "aarch64", 26,
            Instant.parse("2027-01-02T00:00:00Z")))
    }

    @Test fun datesAndStatusMustBeValid() {
        val bad = listOf(
            release().copy(supportStatus = "lts"),
            release().copy(supportCheckedAt = "2027-01-02"),
            release().copy(supportCheckedAt = "2027-01-01T00:00:00Z"),
            release().copy(supportUntil = "2027-02-30"),
            release().copy(verification = "unknown"),
            release().copy(verifiedAt = null),
            release().copy(verifiedAt = "2027-01-01T12:05:01Z"),
        )
        bad.forEach { item -> rejected { verify(catalog(listOf(item))) } }
    }

    @Test fun bundleRoundTripAndDependencyValidation() {
        val original = bundle()
        val decoded = NativeCatalogCodec.decodeBundle(json.encodeToString(original).toByteArray())
        assertEquals(original, decoded)
        NativeCatalogCodec.validateBundle(decoded, release())
    }

    @Test fun phpFpmCandidateHasOneComponentAndACompleteFixedRuntimeProfile() {
        val release = phpRelease()
        assertEquals(release, verify(catalog(listOf(release))).releases.single())
        assertFalse(installable(release))
        val original = phpBundle()
        val decoded = NativeCatalogCodec.decodeBundle(json.encodeToString(original).toByteArray())
        assertEquals(original, decoded)
        NativeCatalogCodec.validateBundle(decoded, release)
    }

    @Test fun phpFpmRequiresAllRuntimeRootsEvenWhenDependenciesDoNotMentionThem() {
        // Required profile roots cannot be bypassed by omitting the producer's Depends edges.
        val original = phpBundle().let { bundle ->
            bundle.copy(packages = bundle.packages.mapValues { (_, pkg) -> pkg.copy(depends = emptyList()) })
        }
        for (root in listOf("php", "php-fpm", "php-gd", "php-sodium", "dash", "sed", "coreutils")) {
            rejected { NativeCatalogCodec.validateBundle(original.copy(packages = original.packages - root), phpRelease()) }
        }
    }

    @Test fun phpFpmAndItsPhpParentAndExtensionsMustHaveTheExactComponentVersion() {
        val original = phpBundle().let { bundle ->
            bundle.copy(packages = bundle.packages.mapValues { (_, pkg) -> pkg.copy(depends = emptyList()) })
        }
        for (root in listOf("php", "php-fpm", "php-gd", "php-sodium")) {
            val changed = original.copy(packages = original.packages +
                (root to original.packages.getValue(root).copy(version = "8.4.16-2")))
            rejected { NativeCatalogCodec.validateBundle(changed, phpRelease()) }
        }
    }

    @Test fun phpFpmSupportPackagesKeepDebianVersionsAndTheCompleteDependencyClosure() {
        val original = phpBundle()
        for (root in listOf("dash", "sed", "coreutils")) {
            val pkg = original.packages.getValue(root)
            val invalidVersion = original.copy(packages = original.packages + (root to pkg.copy(version = "bad")))
            rejected { NativeCatalogCodec.validateBundle(invalidVersion, phpRelease()) }
            for (dependency in listOf("missing", "libtest (>= 2.0)", "libtest (nonsense)")) {
                val changed = original.copy(packages = original.packages + (root to pkg.copy(depends = listOf(dependency))))
                rejected { NativeCatalogCodec.validateBundle(changed, phpRelease()) }
            }
            val valid = original.copy(packages = original.packages +
                (root to pkg.copy(version = "2:0.1~rc1-3", depends = listOf("libtest (>= 1.0~rc1)"))))
            NativeCatalogCodec.validateBundle(valid, phpRelease())
        }
        rejected { NativeCatalogCodec.validateBundle(original.copy(packages = original.packages - "libtest"), phpRelease()) }
    }

    @Test fun phpFpmCannotMixWithAnyOtherSingletonComponent() {
        for (other in listOf("apache2", "lighttpd", "nginx", "pure-ftpd")) {
            val components = phpRelease().components + (other to "1.0")
            rejected { verify(catalog(listOf(phpRelease().copy(components = components)))) }
            val mixed = phpBundle().copy(components = components)
            rejected { NativeCatalogCodec.decodeBundle(json.encodeToString(mixed).toByteArray()) }
            rejected { NativeCatalogCodec.validateBundle(mixed, phpRelease().copy(components = components)) }
        }
        rejected { verify(catalog(listOf(phpRelease().copy(components = emptyMap())))) }
        val mismatchedVersion = phpRelease().copy(components = mapOf("php-fpm" to "8.4.16-2"))
        rejected { verify(catalog(listOf(mismatchedVersion))) }
        rejected { NativeCatalogCodec.validateBundle(phpBundle().copy(components = emptyMap()), phpRelease()) }
    }

    @Test fun bundleMetadataMustExactlyMatchRelease() {
        val bad = listOf(
            bundle().copy(schemaVersion = 2),
            bundle().copy(releaseId = "other"),
            bundle().copy(arch = "arm"),
            bundle().copy(termuxCommit = "d".repeat(40)),
            bundle().copy(recipeSha256 = "d".repeat(64)),
            bundle().copy(components = mapOf("lighttpd" to "1.4.81-1")),
        )
        bad.forEach { item -> rejected { NativeCatalogCodec.validateBundle(item, release()) } }
    }

    @Test fun missingWrongVersionAndMalformedDependenciesRejected() {
        val root = bundle().packages.getValue("lighttpd")
        listOf("missing", "libtest (>= 2.0)", "libtest:any", "libtest (nonsense)").forEach { dep ->
            val changed = bundle().copy(packages = bundle().packages + ("lighttpd" to root.copy(depends = listOf(dep))))
            rejected { NativeCatalogCodec.validateBundle(changed, release()) }
        }
        rejected { NativeCatalogCodec.validateBundle(bundle().copy(packages = bundle().packages - "lighttpd"), release()) }
        val wrongRoot = bundle().copy(packages = bundle().packages + ("lighttpd" to root.copy(version = "1.4.79")))
        rejected { NativeCatalogCodec.validateBundle(wrongRoot, release()) }
    }

    @Test fun dependenciesUseDebianVersionOrdering() {
        val root = bundle().packages.getValue("lighttpd")
        val preRelease = bundle().copy(packages = bundle().packages +
            ("libtest" to bundle().packages.getValue("libtest").copy(version = "1.0~rc1")))
        rejected { NativeCatalogCodec.validateBundle(preRelease, release()) }
        val epoch = bundle().copy(packages = bundle().packages +
            ("libtest" to bundle().packages.getValue("libtest").copy(version = "1:0.1")) +
            ("lighttpd" to root.copy(depends = listOf("libtest (>> 99.0)"))))
        NativeCatalogCodec.validateBundle(epoch, release())
    }

    @Test fun bundlePathsRejectTraversalEmptySegmentsAndDuplicateOwnership() {
        val root = bundle().packages.getValue("lighttpd")
        listOf("", "/bin/lighttpd", "../lighttpd", "bin/../lighttpd", "./lighttpd", "bin//lighttpd",
            "bin/", "bin\\lighttpd", "bin/evil\u0000", "bin/evil\n").forEach { path ->
            val changed = bundle().copy(packages = bundle().packages + ("lighttpd" to root.copy(files = listOf(path))))
            rejected { NativeCatalogCodec.decodeBundle(json.encodeToString(changed).toByteArray()) }
        }
        val duplicate = bundle().copy(packages = bundle().packages +
            ("other" to NativeBundlePackage("1.0", emptyList(), listOf("bin/lighttpd"))))
        rejected { NativeCatalogCodec.validateBundle(duplicate, release()) }
        val samePackageDuplicate = bundle().copy(packages = bundle().packages +
            ("lighttpd" to root.copy(files = listOf("bin/lighttpd", "bin/lighttpd"))))
        rejected { NativeCatalogCodec.validateBundle(samePackageDuplicate, release()) }
    }

    @Test fun bundleManifestMustHaveBetweenOneAndOneHundredThousandFiles() {
        val emptyFiles = bundle().copy(packages = mapOf("lighttpd" to NativeBundlePackage("1.4.80-1", emptyList(), emptyList())))
        rejected { NativeCatalogCodec.validateBundle(emptyFiles, release()) }
        val tooMany = emptyFiles.copy(packages = mapOf("lighttpd" to
            NativeBundlePackage("1.4.80-1", emptyList(), (0..100_000).map { "lib/file$it" })))
        rejected { NativeCatalogCodec.validateBundle(tooMany, release()) }
    }

    companion object {
        // Ephemeral JVM test key only. No production key or private-key fixture is shipped.
        private val signingKey: KeyPair by lazy {
            KeyPairGenerator.getInstance("RSA").apply { initialize(3072) }.generateKeyPair()
        }
        private val trustedKeys: Map<String, String> by lazy {
            mapOf("test" to Base64.getEncoder().encodeToString(signingKey.public.encoded))
        }
    }
}
