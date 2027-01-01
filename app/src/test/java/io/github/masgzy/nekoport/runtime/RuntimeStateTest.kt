package io.github.masgzy.nekoport.runtime

import android.content.Context
import android.util.Log
import io.github.masgzy.nekoport.core.Engine
import org.junit.Assert.*
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import org.mockito.Mockito.`when`
import org.mockito.Mockito.mock
import org.mockito.Mockito.mockStatic
import java.io.File

/** Exercises the real runtime facade against a private temporary filesystem. */
class RuntimeStateTest {
    @get:Rule val temporary = TemporaryFolder()

    private fun context(): Context = mock(Context::class.java).also {
        `when`(it.filesDir).thenReturn(temporary.root)
    }

    private fun state(json: String) {
        File(temporary.root, "runtime").mkdirs()
        File(temporary.root, "runtime/installed.json").writeText(json)
    }

    @Test
    fun partialStaticEngineInstallationIsUsableWithoutPhpOrFtp() {
        val context = context()
        state("""{"packages":{"nginx":{"version":"1","files":["bin/nginx"],"depends":[]}}}""")
        assertTrue(TermuxRuntime.isInstalled(context))
        assertTrue(TermuxRuntime.canServe(context, Engine.NGINX, false))
        assertFalse(TermuxRuntime.canServe(context, Engine.NGINX, true))
        assertFalse(TermuxRuntime.isPackageInstalled(context, RuntimePackage.PURE_FTPD))
    }

    @Test
    fun phpAndFtpDoNotGrantAnyWebEngineCapability() {
        val context = context()
        state("""{"packages":{"php-fpm":"1","pure-ftpd":"1"}}""")
        assertTrue(TermuxRuntime.isInstalled(context))
        assertTrue(TermuxRuntime.isPackageInstalled(context, RuntimePackage.PURE_FTPD))
        for (engine in Engine.entries) assertFalse(TermuxRuntime.canServe(context, engine, false))
    }

    @Test
    fun dependenciesAloneRemainUninstallableWithoutPretendingToBeARuntimeComponent() {
        val context = context()
        state("""{"packages":{"dash":{"version":"1","files":["bin/sh"]}}}""")
        assertFalse(TermuxRuntime.isInstalled(context))
        assertTrue(TermuxRuntime.hasInstalledPackages(context))
    }

    @Test
    fun orphanedPrefixFilesAlsoAllowCleanup() {
        val context = context()
        File(TermuxRuntime.prefixDir(context), "lib").mkdirs()
        assertFalse(TermuxRuntime.isInstalled(context))
        assertTrue(TermuxRuntime.hasInstalledPackages(context))
    }

    @Test
    fun healthySingleEngineDoesNotRequestOptionalComponents() {
        val context = context()
        state("""{"packages":{"nginx":{"version":"1","files":["bin/nginx"]}}}""")
        val binary = File(TermuxRuntime.prefixDir(context), "bin/nginx")
        binary.parentFile!!.mkdirs()
        binary.writeBytes(byteArrayOf(0x7f, 69, 76, 70, 2, 1))
        assertTrue(TermuxRuntime.repairTargets(context).isEmpty())
        binary.writeText("broken")
        assertEquals(setOf("nginx"), TermuxRuntime.repairTargets(context))
    }

    @Test
    fun uninstallRemovesRuntimeButKeepsPromisedDatabaseData() {
        val context = context()
        state("""{"packages":{"nginx":"1"}}""")
        val prefix = TermuxRuntime.prefixDir(context).apply { mkdirs() }
        File(prefix, "binary").writeText("runtime")
        val database = File(TermuxRuntime.runtimeRoot(context), "mariadb/data/user.db")
        database.parentFile!!.mkdirs()
        database.writeText("keep me")
        // Only the platform logger is mocked; filesystem deletion is real.
        mockStatic(Log::class.java).use {
            assertTrue(TermuxRuntime.uninstall(context))
        }
        assertEquals("keep me", database.readText())
        assertFalse(prefix.exists())
        assertFalse(TermuxRuntime.hasInstalledPackages(context))
        assertFalse(File(TermuxRuntime.runtimeRoot(context), "installed.json").exists())
    }

    @Test
    fun publicResolverRejectsMissingAndVersionIncompatibleDependencies() {
        val app = TermuxRuntime.Pkg("app", "1", listOf("lib (>= 2) | fallback (= 3)"), "a.deb")
        val fallback = TermuxRuntime.Pkg("fallback", "3", emptyList(), "b.deb")
        assertEquals(listOf(app, fallback), TermuxRuntime.resolveDependencies(mapOf("app" to app, "fallback" to fallback), listOf("app")))
        assertThrows(IllegalStateException::class.java) { TermuxRuntime.resolveDependencies(mapOf("app" to app), listOf("app")) }
    }
}
