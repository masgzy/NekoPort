package io.github.masgzy.nekoport.runtime

import io.github.masgzy.nekoport.core.Engine
import org.junit.Assert.*
import org.junit.Test

class RuntimeHealthTest {
    @Test
    fun presenceDoesNotMeanEveryServiceCanStart() {
        val installed = setOf("php-fpm", "pure-ftpd")
        assertTrue(RuntimeHealth.hasRuntime(installed))
        for (engine in Engine.entries) assertFalse(RuntimeHealth.canServe(installed, engine, false))
        assertFalse(RuntimeHealth.hasRuntime(emptySet()))
        assertFalse(RuntimeHealth.hasRuntime(setOf("openssl", "dash")))
    }

    @Test
    fun staticNginxNeedsNeitherPhpNorFtp() {
        val installed = setOf("nginx")
        assertTrue(RuntimeHealth.hasRuntime(installed))
        assertTrue(RuntimeHealth.canServe(installed, Engine.NGINX, false))
        assertFalse(RuntimeHealth.canServe(installed, Engine.NGINX, true))
        assertFalse(RuntimeHealth.canServe(installed, Engine.LIGHTTPD, false))
        assertTrue(RuntimeHealth.canServe(installed + "php-fpm", Engine.NGINX, true))
    }

    @Test
    fun everyEngineRequiresItsOwnPackage() {
        for (engine in Engine.entries) {
            val installed = setOf(RuntimePackage.forEngine(engine).packageName, "php-fpm")
            assertTrue(RuntimeHealth.canServe(installed, engine, true))
            for (other in Engine.entries.filter { it != engine }) {
                assertFalse(RuntimeHealth.canServe(installed, other, false))
            }
        }
    }

    @Test
    fun healthyPartialInstallDoesNotRequestUnselectedComponents() {
        val manifests = mapOf("nginx" to listOf("bin/nginx"), "dash" to listOf("bin/sh"))
        val checked = mutableSetOf<String>()
        assertTrue(RuntimeHealth.repairTargets(manifests) { checked += it; true }.isEmpty())
        assertEquals(setOf("bin/nginx", "bin/sh"), checked)
    }

    @Test
    fun missingAndCorruptFilesOnlyRepairTheirOwners() {
        val manifests = mapOf(
            "nginx" to listOf("bin/nginx"),
            "pure-ftpd" to listOf("bin/pure-ftpd", "bin/pure-pw"),
            "libc++" to listOf("lib/libc++_shared.so"),
        )
        val invalid = setOf("bin/pure-pw", "lib/libc++_shared.so")
        assertEquals(setOf("pure-ftpd", "libc++"), RuntimeHealth.repairTargets(manifests) { it !in invalid })
    }

    @Test
    fun legacyManifestWithoutFilesStillRepairsOnlyInstalledComponents() {
        val manifests = mapOf("mariadb" to emptyList<String>())
        assertEquals(setOf("mariadb"), RuntimeHealth.repairTargets(manifests) { false })
        assertTrue(RuntimeHealth.repairTargets(emptyMap()) { error("must not check uninstalled files") }.isEmpty())
    }

    @Test
    fun criticalHelperUsesRecordedOwnerWhenItDiffersFromComponent() {
        val manifests = mapOf("pure-ftpd" to emptyList(), "pure-tools" to listOf("bin/pure-pw"))
        assertEquals(setOf("pure-tools"), RuntimeHealth.repairTargets(manifests) { it != "bin/pure-pw" })
    }
}
