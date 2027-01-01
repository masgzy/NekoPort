package io.github.masgzy.nekoport.runtime

import java.net.URI
import kotlinx.coroutines.runBlocking
import org.junit.Assert.*
import org.junit.Test
import org.mockito.Mockito.mock
import android.content.Context

class NativeRepositoryTest {
    @Test fun onlyOfficialHttpsAssetHostsAreAllowed() {
        for (host in listOf("github.com", "release-assets.githubusercontent.com", "objects.githubusercontent.com")) {
            assertTrue(NativeRepository.allowedDownload(URI("https://$host/path?token=value")))
        }
        for (url in listOf("http://github.com/path", "https://github.com.evil.example/path",
            "https://evil.example/path", "https://user@github.com/path", "https://github.com:443/path",
            "https://github.com/path#fragment", "file:///tmp/archive")) {
            assertFalse(url, NativeRepository.allowedDownload(URI(url)))
        }
    }

    @Test fun emptyTrustStoreRejectsBeforeAnyNetworkOrPreferences() = runBlocking {
        try {
            NativeRepository.catalog(mock(Context::class.java))
            fail("unconfigured release key must refuse installation")
        } catch (expected: IllegalStateException) {
            assertTrue(expected.message.orEmpty().contains("No trusted"))
        }
    }
}
