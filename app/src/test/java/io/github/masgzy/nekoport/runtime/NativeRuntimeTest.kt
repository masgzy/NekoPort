package io.github.masgzy.nekoport.runtime

import android.content.Context
import android.util.Log
import io.github.masgzy.nekoport.core.Engine
import java.io.File
import java.nio.file.Files
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.runBlocking
import org.junit.Assert.*
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import org.mockito.Mockito.`when`
import org.mockito.Mockito.mock
import org.mockito.Mockito.mockStatic

/** Presence and corruption must select native, never silently fall back to legacy executables. */
class NativeRuntimeTest {
    @get:Rule val temporary = TemporaryFolder()

    private fun context() = mock(Context::class.java).also {
        `when`(it.filesDir).thenReturn(temporary.root)
        `when`(it.packageName).thenReturn("io.github.masgzy.nekoport")
    }

    private fun legacy(context: Context) {
        val root = TermuxRuntime.runtimeRoot(context).apply { mkdirs() }
        File(root, "installed.json").writeText("""{"packages":{"lighttpd":{"version":"legacy","files":["bin/lighttpd"]}}}""")
        File(root, "prefix/bin").mkdirs()
        File(root, "prefix/bin/lighttpd").writeText("legacy payload")
    }

    private fun assertFailClosed(context: Context) {
        assertTrue(NativeRuntime.hasPresence(context))
        assertEquals(File(TermuxRuntime.runtimeRoot(context), "usr"), TermuxRuntime.prefixDir(context))
        assertThrows(NativeRuntime.NativeRuntimeException::class.java) { NativeRuntime.packages(context) }
        assertFalse(TermuxRuntime.isInstalled(context))
        assertFalse(TermuxRuntime.isPackageInstalled(context, RuntimePackage.LIGHTTPD))
        assertTrue(TermuxRuntime.hasInstalledPackages(context)) // interrupted installs remain removable
        assertTrue(TermuxRuntime.status(context).isEmpty())
        for (engine in Engine.entries) assertFalse(TermuxRuntime.canServe(context, engine, false))
        assertNull(TermuxRuntime.detectVersion(context, RuntimePackage.LIGHTTPD))
        assertNull(TermuxRuntime.rawVersionOutput(context, RuntimePackage.LIGHTTPD))
        assertTrue(TermuxRuntime.repairTargets(context).isEmpty())
    }

    @Test fun everyInterruptedNativeMarkerBlocksLegacyFallback() {
        val context = context()
        legacy(context)
        for (name in listOf("usr", "native-state.json", "native-state.json.tmp", "native-staging", "native-journal.json")) {
            val marker = File(TermuxRuntime.runtimeRoot(context), name)
            marker.writeText("incomplete")
            assertFailClosed(context)
            assertTrue(marker.delete())
        }
        assertFalse(NativeRuntime.hasPresence(context))
        assertTrue(TermuxRuntime.isPackageInstalled(context, RuntimePackage.LIGHTTPD))
    }

    @Test fun danglingNativeSymlinkAlsoBlocksLegacyFallback() {
        val context = context()
        legacy(context)
        Files.createSymbolicLink(File(TermuxRuntime.runtimeRoot(context), "usr").toPath(), File(temporary.root, "missing").toPath())
        assertFailClosed(context)
    }

    @Test fun malformedStateFailsClosedEvenWithoutLegacyManifest() {
        val context = context()
        File(TermuxRuntime.runtimeRoot(context), "usr").mkdirs()
        File(TermuxRuntime.runtimeRoot(context), "native-state.json").writeText("""{"schemaVersion":999,"packages":{"lighttpd":"fake"}}""")
        assertFailClosed(context)
    }

    // Mockito static mocks are thread-local. install uses Dispatchers.IO, so create
    // the Log mock on that same dispatcher rather than on the JUnit thread.
    @Test fun legacyInstallAndRepairRefuseNativePresenceBeforeNetworkOrMutation() = runBlocking(Dispatchers.IO) {
        val context = context()
        legacy(context)
        val marker = File(TermuxRuntime.runtimeRoot(context), "native-journal.json").apply { writeText("interrupted") }
        val before = File(TermuxRuntime.runtimeRoot(context), "installed.json").readText()
        mockStatic(Log::class.java).use {
            val result = TermuxRuntime.install(context, "not-a-network-url", forcePackages = setOf("lighttpd")) {}
            assertTrue(result.isFailure)
            assertTrue(result.exceptionOrNull()!!.message!!.contains("Native runtime"))
        }
        assertEquals(before, File(TermuxRuntime.runtimeRoot(context), "installed.json").readText())
        assertEquals("interrupted", marker.readText())
        assertEquals("legacy payload", File(TermuxRuntime.runtimeRoot(context), "prefix/bin/lighttpd").readText())
        assertFalse(TermuxRuntime.mutationMutex.isLocked)
    }

    @Test fun singleComponentRemovalIsRejectedButFullRemovalRetainsDatabaseData() = runBlocking {
        val context = context()
        val root = TermuxRuntime.runtimeRoot(context).apply { mkdirs() }
        File(root, "native-state.json").writeText("broken")
        val database = File(root, "mariadb/data/user.db")
        database.parentFile!!.mkdirs()
        database.writeText("keep")
        val result = TermuxRuntime.uninstallPackage(context, RuntimePackage.LIGHTTPD)
        assertTrue(result.isFailure)
        assertTrue(result.exceptionOrNull()!!.message!!.contains("whole runtime"))
        assertTrue(NativeRuntime.hasPresence(context))
        mockStatic(Log::class.java).use { assertTrue(TermuxRuntime.uninstall(context)) }
        assertEquals("keep", database.readText())
        assertFalse(NativeRuntime.hasPresence(context))
        assertFalse(TermuxRuntime.hasInstalledPackages(context))
        assertFalse(TermuxRuntime.mutationMutex.isLocked)
    }
}
