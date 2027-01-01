package io.github.masgzy.nekoport.runtime

import android.content.Context
import android.os.Build
import java.io.File
import java.io.IOException
import java.net.HttpURLConnection
import java.net.URI
import java.time.Instant
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withContext

/** A deliberately closed trust store: add a reviewed public key only after release validation.
 * Private signing keys must never be included in the application or build artifacts.
 */
internal object NativeRepository {
    private const val CATALOG_URL = "https://github.com/masgzy/NekoPort/releases/download/runtime-catalog/catalog.json"
    private val trustedKeys: Map<String, String> = emptyMap()
    private val mutex = Mutex()
    private const val MAX_ARCHIVE = 256L * 1024 * 1024

    fun architecture(): String = when (Build.SUPPORTED_ABIS.firstOrNull()) {
        "arm64-v8a" -> "aarch64"
        "armeabi-v7a" -> "arm"
        "x86_64" -> "x86_64"
        "x86" -> "i686"
        else -> "unsupported"
    }

    suspend fun catalog(context: Context): NativeCatalog = mutex.withLock {
        withContext(Dispatchers.IO) {
            check(trustedKeys.isNotEmpty()) {
                "No trusted native runtime release key is configured; candidate builds cannot be installed."
            }
            val preferences = context.getSharedPreferences("native-catalog-trust", Context.MODE_PRIVATE)
            val minimum = preferences.getLong("revision", 0)
            val raw = bytes(CATALOG_URL, 1024 * 1024)
            val signature = bytes("$CATALOG_URL.sig", 16 * 1024)
            NativeCatalogCodec.verify(raw, signature, trustedKeys, minimum, Instant.now()).also {
                check(preferences.edit().putLong("revision", it.revision).commit()) {
                    "Cannot persist native catalog rollback protection"
                }
            }
        }
    }

    fun selectable(context: Context, catalog: NativeCatalog): List<NativeRelease> {
        val now = Instant.now()
        if (!Instant.parse(catalog.expiresAt).isAfter(now)) return emptyList()
        return catalog.releases.filter {
            NativeCatalogCodec.installable(it, context.packageName, architecture(), Build.VERSION.SDK_INT, now)
        }.sortedWith(compareBy({ it.component }, { it.branch }))
    }

    /** Re-fetch the signed catalog at confirmation, never trust a stale UI selection. */
    suspend fun requireAuthorized(context: Context, release: NativeRelease) {
        val fresh = catalog(context)
        check(release in selectable(context, fresh)) { "Selected native release is no longer authorized" }
    }

    suspend fun download(context: Context, catalog: NativeCatalog, release: NativeRelease): File {
        check(release in selectable(context, catalog)) { "Selected native release is not installable" }
        requireAuthorized(context, release)
        require(release.archiveBytes in 1..MAX_ARCHIVE) { "Native archive exceeds size limit" }
        return withContext(Dispatchers.IO) {
            val file = File.createTempFile("neko-native-", ".tar.gz", context.cacheDir)
            try {
                connection(release.archiveUrl).let { connection ->
                    try {
                        if (connection.contentLengthLong >= 0) check(connection.contentLengthLong == release.archiveBytes) {
                            "Native archive Content-Length mismatch"
                        }
                        connection.inputStream.use { input ->
                            file.outputStream().use { output ->
                                val buffer = ByteArray(64 * 1024)
                                var total = 0L
                                while (true) {
                                    val count = input.read(buffer)
                                    if (count < 0) break
                                    total += count
                                    check(total <= release.archiveBytes) { "Native archive exceeds declared size" }
                                    output.write(buffer, 0, count)
                                }
                                check(total == release.archiveBytes) { "Native archive truncated" }
                            }
                        }
                    } finally { connection.disconnect() }
                }
                // The archive boundary rechecks SHA256 and size before any extraction.
                file
            } catch (error: Throwable) {
                file.delete()
                throw error
            }
        }
    }

    private fun bytes(url: String, limit: Int): ByteArray {
        val connection = connection(url)
        try {
            require(connection.contentLengthLong <= limit) { "Native metadata exceeds size limit" }
            return connection.inputStream.use { input ->
                val output = java.io.ByteArrayOutputStream()
                val buffer = ByteArray(8192)
                while (true) {
                    val count = input.read(buffer)
                    if (count < 0) break
                    require(output.size().toLong() + count <= limit) { "Native metadata exceeds size limit" }
                    output.write(buffer, 0, count)
                }
                output.toByteArray()
            }
        } finally { connection.disconnect() }
    }

    private fun connection(initial: String): HttpURLConnection {
        var url = URI(initial)
        repeat(6) {
            require(allowedDownload(url)) { "Untrusted native download redirect" }
            val connection = url.toURL().openConnection() as HttpURLConnection
            connection.instanceFollowRedirects = false
            connection.connectTimeout = 15_000
            connection.readTimeout = 30_000
            connection.setRequestProperty("Accept-Encoding", "identity")
            connection.setRequestProperty("User-Agent", "NekoPort-native/1")
            try {
                when (val status = connection.responseCode) {
                    200 -> return connection
                    301, 302, 303, 307, 308 -> {
                        val location = connection.getHeaderField("Location") ?: throw IOException("Redirect without Location")
                        url = url.resolve(location)
                        connection.disconnect()
                    }
                    else -> throw IOException("Native download HTTP $status")
                }
            } catch (error: Throwable) {
                connection.disconnect()
                throw error
            }
        }
        throw IOException("Too many native download redirects")
    }

    internal fun allowedDownload(uri: URI): Boolean = uri.scheme == "https" &&
        uri.port == -1 && uri.rawUserInfo == null && uri.rawFragment == null &&
        uri.host in setOf("github.com", "release-assets.githubusercontent.com", "objects.githubusercontent.com")
}
