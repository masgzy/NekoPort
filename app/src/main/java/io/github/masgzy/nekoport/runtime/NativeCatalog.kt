package io.github.masgzy.nekoport.runtime

import java.net.URI
import java.security.KeyFactory
import java.security.Signature
import java.security.interfaces.RSAPublicKey
import java.security.spec.X509EncodedKeySpec
import java.time.Duration
import java.time.Instant
import java.time.LocalDate
import java.time.ZoneOffset
import java.time.temporal.ChronoUnit
import java.util.Base64
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.Json

@Serializable
internal data class NativeCatalog(
    val schemaVersion: Int = 1,
    val revision: Long,
    val generatedAt: String,
    val expiresAt: String,
    val releases: List<NativeRelease>,
)

@Serializable
internal data class NativeRelease(
    val id: String,
    val component: String,
    val branch: String,
    val upstreamVersion: String,
    val packageVersion: String,
    val applicationId: String,
    val arch: String,
    val minSdk: Int,
    val prefix: String,
    val termuxCommit: String,
    val recipeSha256: String,
    val supportStatus: String,
    /** UTC calendar dates (YYYY-MM-DD), not timestamps. Until includes the entire day. */
    val supportCheckedAt: String,
    val supportUntil: String? = null,
    val verification: String,
    val verifiedAt: String? = null,
    val archiveUrl: String,
    val archiveSha256: String,
    val archiveBytes: Long,
    val unpackedBytes: Long,
    val components: Map<String, String>,
)

@Serializable
internal data class NativeBundle(
    val schemaVersion: Int = 1,
    val releaseId: String,
    val applicationId: String,
    val arch: String,
    val prefix: String,
    val termuxCommit: String,
    val recipeSha256: String,
    val components: Map<String, String>,
    val packages: Map<String, NativeBundlePackage>,
)

@Serializable
internal data class NativeBundlePackage(
    val version: String,
    val depends: List<String>,
    val files: List<String>,
)

@Serializable
private data class NativeCatalogSignature(val keyId: String, val signature: String)

/** Pure JVM trust boundary. No Android state, network requests, or filesystem writes. */
internal object NativeCatalogCodec {
    private const val MAX_CATALOG_BYTES = 1024 * 1024
    private const val MAX_BUNDLE_BYTES = 2 * 1024 * 1024
    private const val MAX_SIGNATURE_BYTES = 16 * 1024
    private const val APP_ID = "io.github.masgzy.nekoport"
    private val architectures = setOf("aarch64", "arm", "x86_64", "i686")
    private val components = setOf("lighttpd", "nginx", "pure-ftpd", "apache2", "php-fpm")
    private val sha256 = Regex("[0-9a-f]{64}")
    private val commit = Regex("[0-9a-f]{40}")
    private val identifier = Regex("[A-Za-z0-9][A-Za-z0-9._-]{0,127}")
    private val packageName = Regex("[a-z0-9][a-z0-9+.-]*")
    private val archivePath = Regex(
        "/masgzy/NekoPort/releases/download/runtime-[A-Za-z0-9][A-Za-z0-9._-]*/[A-Za-z0-9][A-Za-z0-9._+-]*",
    )
    private val futureTolerance = Duration.ofMinutes(5)
    private val maxCatalogAge = Duration.ofDays(30)
    private val json = Json {
        ignoreUnknownKeys = false
        isLenient = false
        coerceInputValues = false
        allowSpecialFloatingPointValues = false
    }

    /** Verifies the exact downloaded bytes before parsing any executable metadata. */
    fun verify(
        raw: ByteArray,
        signatureJson: ByteArray,
        trustedKeys: Map<String, String>,
        minimumRevision: Long,
        now: Instant,
    ): NativeCatalog = checked("native catalog") {
        require(raw.isNotEmpty() && raw.size <= MAX_CATALOG_BYTES) { "catalog size limit" }
        require(signatureJson.isNotEmpty() && signatureJson.size <= MAX_SIGNATURE_BYTES) { "signature size limit" }
        require(minimumRevision >= 0) { "invalid minimum revision" }
        val envelope = json.decodeFromString(NativeCatalogSignature.serializer(), utf8(signatureJson))
        require(envelope.keyId.isNotBlank()) { "missing key id" }
        val encodedKey = requireNotNull(trustedKeys[envelope.keyId]) { "untrusted signing key" }
        val key = KeyFactory.getInstance("RSA").generatePublic(
            X509EncodedKeySpec(Base64.getDecoder().decode(encodedKey)),
        ) as? RSAPublicKey ?: throw IllegalArgumentException("not an RSA public key")
        require(key.modulus.bitLength() >= 3072) { "RSA key must be at least 3072 bits" }
        val verifier = Signature.getInstance("SHA256withRSA")
        verifier.initVerify(key)
        verifier.update(raw)
        require(verifier.verify(Base64.getDecoder().decode(envelope.signature))) { "invalid catalog signature" }
        val catalog = json.decodeFromString(NativeCatalog.serializer(), utf8(raw))
        require(catalog.schemaVersion == 1) { "unsupported catalog schema" }
        require(catalog.revision >= minimumRevision && catalog.revision >= 0) { "catalog revision rollback" }
        val generated = timestamp(catalog.generatedAt, "generatedAt")
        val expires = timestamp(catalog.expiresAt, "expiresAt")
        require(!generated.isAfter(now.plus(futureTolerance))) { "catalog generated in the future" }
        require(expires.isAfter(generated)) { "catalog expiration precedes generation" }
        require(Duration.between(generated, expires) <= maxCatalogAge) { "catalog lifetime exceeds 30 days" }
        require(expires.isAfter(now)) { "catalog expired" }
        val ids = hashSetOf<String>()
        val verifiedBranches = hashSetOf<List<String>>()
        for (release in catalog.releases) {
            validateRelease(release, now)
            require(ids.add(release.id)) { "duplicate release id" }
            if (release.verification == "verified") {
                require(verifiedBranches.add(listOf(release.component, release.branch, release.applicationId, release.arch))) {
                    "multiple verified releases for one branch and target"
                }
            }
        }
        catalog
    }

    /**
     * minSdk here is the device's API level, not the catalog's required API.
     * Callers must also hold a currently verified catalog; this predicate cannot
     * establish catalog authenticity, expiry, or persisted revision on its own.
     */
    fun installable(
        release: NativeRelease,
        applicationId: String,
        arch: String,
        minSdk: Int,
        now: Instant,
    ): Boolean = runCatching {
        validateRelease(release, now)
        val today = now.atOffset(ZoneOffset.UTC).toLocalDate()
        release.applicationId == applicationId && release.arch == arch &&
            minSdk >= release.minSdk && release.verification == "verified" &&
            release.supportStatus in setOf("active", "security") &&
            ChronoUnit.DAYS.between(date(release.supportCheckedAt, "supportCheckedAt"), today) <= 90 &&
            (release.supportUntil?.let { !date(it, "supportUntil").isBefore(today) } ?: true)
    }.getOrDefault(false)

    fun decodeBundle(raw: ByteArray): NativeBundle = checked("native bundle") {
        require(raw.isNotEmpty() && raw.size <= MAX_BUNDLE_BYTES) { "bundle metadata size limit" }
        json.decodeFromString(NativeBundle.serializer(), utf8(raw)).also(::validateBundleStructure)
    }

    /** Cross-check authenticated release identity, package ownership, and the complete dependency closure. */
    fun validateBundle(bundle: NativeBundle, release: NativeRelease): Unit = checked("native bundle") {
        validateBundleStructure(bundle)
        require(bundle.releaseId == release.id && bundle.applicationId == release.applicationId &&
            bundle.arch == release.arch && bundle.prefix == release.prefix &&
            bundle.termuxCommit == release.termuxCommit && bundle.recipeSha256 == release.recipeSha256 &&
            bundle.components == release.components
        ) { "bundle does not match authenticated release" }
        val versions = bundle.packages.mapValues { it.value.version }
        for ((name, version) in bundle.components) {
            require(versions[name] == version) { "missing or mismatched component root: $name" }
        }
        bundle.components["php-fpm"]?.let { phpVersion ->
            for (name in listOf("php", "php-fpm", "php-gd", "php-sodium")) {
                require(versions[name] == phpVersion) { "missing or mismatched PHP root: $name" }
            }
            for (name in listOf("dash", "sed", "coreutils")) {
                require(name in versions) { "missing PHP support root: $name" }
            }
        }
        for ((name, pkg) in bundle.packages) {
            for (dependency in pkg.depends) {
                require(DependencyResolver.isSatisfied(dependency, versions)) { "unsatisfied dependency of $name: $dependency" }
            }
        }
    }

    private fun validateRelease(release: NativeRelease, now: Instant) {
        safeIdentifier(release.id, "release id")
        safeIdentifier(release.branch, "branch")
        require(release.component in components) { "unsupported native component" }
        version(release.upstreamVersion)
        version(release.packageVersion)
        target(release.applicationId, release.arch, release.prefix)
        require(release.minSdk >= 26) { "unsupported minimum API" }
        provenance(release.termuxCommit, release.recipeSha256)
        require(release.supportStatus in setOf("active", "security", "eol")) { "invalid support status" }
        val checked = date(release.supportCheckedAt, "supportCheckedAt")
        require(!checked.isAfter(now.atOffset(ZoneOffset.UTC).toLocalDate())) { "support checked in the future" }
        release.supportUntil?.let { date(it, "supportUntil") }
        require(release.verification in setOf("candidate", "verified")) { "invalid verification status" }
        if (release.verification == "verified") require(release.verifiedAt != null) { "verifiedAt required" }
        release.verifiedAt?.let {
            require(!timestamp(it, "verifiedAt").isAfter(now.plus(futureTolerance))) { "verified in the future" }
        }
        validateArchiveUrl(release.archiveUrl)
        require(sha256.matches(release.archiveSha256)) { "invalid archive SHA256" }
        require(release.archiveBytes > 0 && release.unpackedBytes > 0) { "invalid archive sizes" }
        require(release.components == mapOf(release.component to release.packageVersion)) { "unsupported component mapping" }
    }

    private fun validateBundleStructure(bundle: NativeBundle) {
        require(bundle.schemaVersion == 1) { "unsupported bundle schema" }
        safeIdentifier(bundle.releaseId, "release id")
        target(bundle.applicationId, bundle.arch, bundle.prefix)
        provenance(bundle.termuxCommit, bundle.recipeSha256)
        require(bundle.components.size == 1 && bundle.components.keys.single() in components) { "unsupported component mapping" }
        bundle.components.values.forEach(::version)
        require(bundle.packages.isNotEmpty()) { "empty bundle packages" }
        val owners = hashSetOf<String>()
        for ((name, pkg) in bundle.packages) {
            require(packageName.matches(name)) { "invalid package name" }
            version(pkg.version)
            pkg.files.forEach { path ->
                require(safeFilePath(path)) { "unsafe bundle path: $path" }
                require(owners.add(path)) { "duplicate file ownership: $path" }
                require(owners.size <= 100_000) { "too many bundle files" }
            }
        }
        require(owners.isNotEmpty()) { "empty bundle file manifest" }
    }

    private fun target(applicationId: String, arch: String, prefix: String) {
        require(applicationId == APP_ID || applicationId == "$APP_ID.ci") { "unsupported application id" }
        require(arch in architectures) { "unsupported architecture" }
        require(prefix == "/data/data/$applicationId/files/runtime/usr") { "incorrect native prefix" }
    }

    private fun provenance(termuxCommit: String, recipeSha256: String) {
        require(commit.matches(termuxCommit)) { "invalid Termux commit" }
        require(sha256.matches(recipeSha256)) { "invalid recipe SHA256" }
    }

    private fun safeIdentifier(value: String, label: String) {
        require(identifier.matches(value) && !value.contains("..")) { "invalid $label" }
    }

    private fun version(value: String) {
        DebianVersion.compare(value, value)
    }

    private fun timestamp(value: String, label: String): Instant = checked(label) { Instant.parse(value) }

    private fun date(value: String, label: String): LocalDate = checked(label) {
        require(Regex("[0-9]{4}-[0-9]{2}-[0-9]{2}").matches(value)) { "invalid $label date" }
        LocalDate.parse(value)
    }

    private fun safeFilePath(path: String): Boolean = path.isNotEmpty() &&
        !path.startsWith('/') && !path.contains('\\') &&
        path.none { it.isISOControl() } &&
        path.split('/').all { it.isNotEmpty() && it != "." && it != ".." }

    private fun validateArchiveUrl(value: String) {
        val uri = checked("archive URL") { URI(value) }
        require(uri.scheme == "https" && uri.host == "github.com" && uri.rawAuthority == "github.com" &&
            uri.userInfo == null && uri.port == -1 && uri.rawQuery == null && uri.rawFragment == null &&
            !value.contains('%') && !value.contains("..") && archivePath.matches(uri.rawPath.orEmpty())
        ) { "untrusted archive URL" }
    }

    private fun utf8(raw: ByteArray): String = Charsets.UTF_8.newDecoder().decode(java.nio.ByteBuffer.wrap(raw)).toString()

    private inline fun <T> checked(label: String, block: () -> T): T = try {
        block()
    } catch (error: IllegalArgumentException) {
        throw error
    } catch (error: Exception) {
        throw IllegalArgumentException("invalid $label", error)
    }
}
