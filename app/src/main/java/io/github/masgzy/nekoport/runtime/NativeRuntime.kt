package io.github.masgzy.nekoport.runtime

import android.content.Context
import android.os.Build
import java.io.File
import java.io.FileOutputStream
import java.io.IOException
import java.nio.file.Files
import java.nio.file.LinkOption
import java.time.Instant
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withContext
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.Json

/** Native bundles never share their prefix, manifest, or dependency resolver with legacy installs. */
internal object NativeRuntime {
    private val json = Json { ignoreUnknownKeys = false; isLenient = false; coerceInputValues = false }
    private const val MAX_STATE_BYTES = 4L * 1024 * 1024
    private val markers = listOf("usr", "native-state.json", "native-state.json.tmp", "native-staging", "native-journal.json")

    @Serializable
    internal data class State(val schemaVersion: Int = 1, val release: NativeRelease, val bundle: NativeBundle, val installedAt: String)

    internal class NativeRuntimeException(message: String, cause: Throwable? = null) : IOException(message, cause)

    private fun root(context: Context) = File(context.filesDir, "runtime")
    fun prefixDir(context: Context) = File(root(context), "usr")
    private fun present(file: File) = Files.exists(file.toPath(), LinkOption.NOFOLLOW_LINKS)

    /** Includes interrupted/invalid installations and dangling links: presence is not usability. */
    fun hasPresence(context: Context): Boolean = markers.any { present(File(root(context), it)) }

    private fun archs(): List<String> = Build.SUPPORTED_ABIS.orEmpty().mapNotNull {
        when (it) {
            "arm64-v8a" -> "aarch64"
            "armeabi-v7a" -> "arm"
            "x86_64" -> "x86_64"
            "x86" -> "i686"
            else -> null
        }
    }

    private fun checkTarget(context: Context, release: NativeRelease) {
        check(release.applicationId == context.packageName && release.arch in archs() && Build.VERSION.SDK_INT >= release.minSdk) {
            "Native bundle does not match this application, device ABI, or Android API."
        }
        check(prefixDir(context).canonicalPath == File(release.prefix).canonicalPath) {
            "Native bundle was built for a different private runtime prefix."
        }
        check(!Files.isSymbolicLink(root(context).toPath()) &&
            root(context).canonicalFile.parentFile == context.filesDir.canonicalFile) {
            "Runtime directory must not be redirected."
        }
    }

    /** Strict reads: callers may hide capabilities on failure, but must not try legacy state. */
    fun packages(context: Context): Map<String, InstalledPackage> = checked("Native runtime is incomplete or damaged; uninstall it before reinstalling.") {
        val directory = root(context)
        check(hasPresence(context)) { "No native installation." }
        check(listOf("native-staging", "native-journal.json", "native-state.json.tmp").none {
            present(File(directory, it))
        }) { "Interrupted native transaction." }
        val file = File(directory, "native-state.json")
        check(file.isFile && !Files.isSymbolicLink(file.toPath()) && file.length() in 1..MAX_STATE_BYTES) { "Missing or invalid native state." }
        val text = Charsets.UTF_8.newDecoder().decode(java.nio.ByteBuffer.wrap(file.readBytes())).toString()
        val state = json.decodeFromString(State.serializer(), text)
        check(state.schemaVersion == 1) { "Unsupported native state schema." }
        checkTarget(context, state.release)
        val installedAt = Instant.parse(state.installedAt)
        check(!installedAt.isAfter(Instant.now().plusSeconds(300)) && NativeCatalogCodec.installable(
            state.release, context.packageName, state.release.arch, Build.VERSION.SDK_INT, installedAt,
        )) { "Invalid native release eligibility record." }
        // Persisted state need not expire merely because a support date passes. Install-time
        // eligibility is checked separately; metadata/ownership/dependencies still must match.
        NativeCatalogCodec.validateBundle(state.bundle, state.release)
        val prefix = prefixDir(context)
        check(prefix.isDirectory && !Files.isSymbolicLink(prefix.toPath())) { "Missing native prefix." }
        check(!present(File(directory, "installed.json")) && !present(File(directory, "prefix"))) { "Mixed legacy/native runtime." }
        val canonical = prefix.canonicalPath + File.separator
        state.bundle.packages.forEach { (_, pkg) ->
            pkg.files.forEach { rel ->
                val payload = File(prefix, rel)
                check(payload.isFile && payload.canonicalPath.startsWith(canonical)) { "Missing or redirected native payload: $rel" }
            }
        }
        state.bundle.components.keys.forEach { name ->
            val component = RuntimePackage.ALL.singleOrNull { it.packageName == name }
                ?: error("Unsupported native component.")
            NativeArchive.validateElf(File(prefix, "bin/${component.binary}"), state.release.arch)
        }
        state.bundle.packages.mapValues { (_, pkg) -> InstalledPackage(pkg.version, pkg.files, pkg.depends) }
    }

    /** Offline, first-install only. The caller supplies a release from its authenticated catalog. */
    suspend fun install(context: Context, archive: File, release: NativeRelease): NativeBundle = withContext(Dispatchers.IO) {
        TermuxRuntime.mutationMutex.withLock {
            checked("Native installation failed; existing configuration was not replaced.") {
                check(NativeCatalogCodec.installable(release, context.packageName, release.arch, Build.VERSION.SDK_INT, Instant.now()) && release.arch in archs()) {
                    "This release is not currently verified, supported, or compatible with this device."
                }
                checkTarget(context, release)
                installInto(root(context), archive, release)
            }
        }
    }

    /** Filesystem transaction only. Production callers must validate target/trust and hold mutationMutex. */
    internal fun installInto(
        directory: File,
        archive: File,
        release: NativeRelease,
        rename: (File, File) -> Boolean = { source, target -> source.renameTo(target) },
    ): NativeBundle {
        check(!Files.isSymbolicLink(directory.toPath())) { "Runtime directory must not be redirected." }
        check(markers.none { present(File(directory, it)) }) {
            "A native installation or unfinished transaction already exists. Updates are not supported; uninstall first."
        }
        check(!present(File(directory, "installed.json")) && !present(File(directory, "prefix"))) {
            "Legacy runtime files are present. Uninstall the legacy runtime first; no files were changed."
        }
        val createdRoot = !present(directory)
        check(directory.isDirectory || directory.mkdirs()) { "Cannot create runtime directory." }
        val staging = File(directory, "native-staging")
        val journal = File(directory, "native-journal.json")
        val pending = File(directory, "native-state.json.tmp")
        val state = File(directory, "native-state.json")
        val prefix = File(directory, "usr")
        var ownJournal = false
        var ownPending = false
        var ownPrefix = false
        var ownState = false
        var ownStaging = false
        try {
            check(journal.createNewFile()) { "Native journal already exists." }
            ownJournal = true
            journal.writeText("{\"schemaVersion\":1,\"operation\":\"first-install\"}")
            val bundle = NativeArchive.extract(archive, staging, release)
            ownStaging = true
            NativeCatalogCodec.validateBundle(bundle, release)
            check(pending.createNewFile()) { "Native state transaction already exists." }
            ownPending = true
            FileOutputStream(pending).use { out ->
                out.write(json.encodeToString(State.serializer(), State(
                    release = release, bundle = bundle, installedAt = Instant.now().toString(),
                )).toByteArray(Charsets.UTF_8))
                out.fd.sync()
            }
            check(!present(prefix) && rename(File(staging, "prefix"), prefix)) { "Cannot activate native prefix." }
            ownPrefix = true
            check(!present(state) && rename(pending, state)) { "Cannot commit native state." }
            ownState = true
            check(staging.deleteRecursively()) { "Cannot remove native staging directory." }
            check(journal.delete()) { "Cannot complete native transaction." }
            ownJournal = false
            return bundle
        } catch (error: Throwable) {
            // These names were absent before this transaction. Never remove user configuration,
            // legacy state, archives, or a pre-existing prefix during rollback.
            var cleaned = true
            if (ownState) cleaned = state.delete() && cleaned
            if (ownPrefix) cleaned = prefix.deleteRecursively() && cleaned
            if (ownPending && present(pending)) cleaned = pending.delete() && cleaned
            if (present(staging)) cleaned = if (ownStaging) staging.deleteRecursively() && cleaned else false
            if (ownJournal && cleaned) journal.delete() // leave a fail-closed marker if rollback failed
            if (createdRoot) directory.delete() // succeeds only when empty
            throw error
        }
    }

    private inline fun <T> checked(message: String, action: () -> T): T = try {
        action()
    } catch (error: Exception) {
        if (error is kotlinx.coroutines.CancellationException) throw error
        throw NativeRuntimeException("$message ${error.message.orEmpty()}", error)
    }
}
