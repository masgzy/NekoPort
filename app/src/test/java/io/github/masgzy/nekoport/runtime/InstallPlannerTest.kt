package io.github.masgzy.nekoport.runtime

import org.junit.Assert.*
import org.junit.Test

class InstallPlannerTest {
    private data class Pkg(val name: String, val version: String, val depends: List<String> = emptyList())

    private fun plan(
        closure: List<Pkg>, installed: Map<String, String>, force: Boolean = false,
        repair: Set<String> = emptySet(),
        installedDependencies: Map<String, List<String>?> = emptyMap(),
        requestedPackages: Set<String> = closure.mapTo(linkedSetOf()) { it.name },
    ) = InstallPlanner.packagesToExtract(
        closure, installed, Pkg::name, Pkg::version, Pkg::depends, force, repair, installedDependencies, requestedPackages,
    ).map { it.name }

    @Test
    fun skipsAlreadyInstalledPackagesWithoutClaimingNewVersions() {
        val closure = listOf(Pkg("nginx", "2"), Pkg("lib", "2"))
        assertEquals(listOf("nginx"), plan(closure, mapOf("lib" to "1")))
        assertTrue(plan(closure, mapOf("nginx" to "1", "lib" to "1")).isEmpty())
    }

    @Test
    fun exactDependencyUpgradesInstalledLibraryInsteadOfKeepingIncompatibleVersion() {
        val closure = listOf(Pkg("php-fpm", "8.5.14", listOf("php (= 8.5.14)")), Pkg("php", "8.5.14"))
        assertEquals(listOf("php-fpm", "php"), plan(closure, mapOf("php" to "8.4.0")))
    }

    @Test
    fun compatibleInstalledDependencyIsRetainedEvenWhenIndexIsNewer() {
        val closure = listOf(Pkg("nginx", "2", listOf("lib (>= 1)")), Pkg("lib", "3"))
        assertEquals(listOf("nginx"), plan(closure, mapOf("lib" to "2")))
    }

    @Test
    fun repairOnlyReextractsTargetAndDoesNotUpgradeUnrelatedPackages() {
        val closure = listOf(Pkg("nginx", "2"), Pkg("dash", "2"))
        assertEquals(listOf("nginx"), plan(
            closure, mapOf("nginx" to "1", "dash" to "1"), repair = setOf("nginx"),
            installedDependencies = mapOf("dash" to emptyList()),
        ))
    }

    @Test
    fun forceUpdatesTheWholeRequestedClosure() {
        val closure = listOf(Pkg("nginx", "2"), Pkg("dash", "2"))
        assertEquals(listOf("nginx", "dash"), plan(closure, mapOf("nginx" to "1", "dash" to "1"), force = true))
    }

    @Test
    fun transitiveExactDependenciesAreUpdatedTogether() {
        val closure = listOf(
            Pkg("front", "2", listOf("middle (= 2)")),
            Pkg("middle", "2", listOf("base (= 2)")), Pkg("base", "2"),
        )
        assertEquals(listOf("front", "middle", "base"), plan(closure, mapOf("middle" to "1", "base" to "1")))
    }

    @Test
    fun retainedOldConsumerUsesItsRecordedDependenciesNotTheNewIndexMetadata() {
        val closure = listOf(Pkg("front", "2", listOf("lib (= 2)")), Pkg("lib", "2"), Pkg("dash", "1"))
        assertEquals(listOf("dash"), plan(
            closure, mapOf("front" to "1", "lib" to "1", "dash" to "1"), repair = setOf("dash"),
            installedDependencies = mapOf("front" to listOf("lib (= 1)"), "lib" to emptyList()),
        ))
    }

    @Test
    fun libraryUpgradeAlsoUpdatesIncompatibleOldReverseConsumer() {
        val closure = listOf(
            Pkg("addon", "2", listOf("lib (= 2)")),
            Pkg("front", "2", listOf("lib (= 2)")), Pkg("lib", "2"),
        )
        assertEquals(listOf("addon", "front", "lib"), plan(
            closure, mapOf("front" to "1", "lib" to "1"),
            installedDependencies = mapOf("front" to listOf("lib (= 1)"), "lib" to emptyList()),
        ))
    }

    @Test
    fun unknownLegacyConsumerIsSynchronizedWhenAnInstalledLibraryVersionChanges() {
        val closure = listOf(
            Pkg("addon", "2", listOf("lib (= 2)")),
            Pkg("front", "2", listOf("lib (= 2)")), Pkg("lib", "2"),
        )
        assertEquals(listOf("addon", "front", "lib"), plan(closure, mapOf("front" to "1", "lib" to "1")))
    }

    @Test
    fun legacyConsumerIsNotInventedNewDependenciesDuringUnrelatedRepair() {
        val closure = listOf(Pkg("front", "2", listOf("lib (= 2)")), Pkg("lib", "2"), Pkg("dash", "1"))
        assertEquals(listOf("dash"), plan(
            closure, mapOf("front" to "1", "lib" to "1", "dash" to "1"), repair = setOf("dash"),
        ))
    }

    @Test
    fun compatibleKnownReverseConsumerCanRemainAtOlderVersion() {
        val closure = listOf(
            Pkg("addon", "2", listOf("lib (= 2)")), Pkg("front", "2"), Pkg("lib", "2"),
        )
        assertEquals(listOf("addon", "lib"), plan(
            closure, mapOf("front" to "1", "lib" to "1"),
            installedDependencies = mapOf("front" to listOf("lib (>= 1)")),
        ))
    }

    @Test
    fun retainedOldConsumerNewRepoDependencyMustNotInstallDuringUnrelatedRepair() {
        val closure = listOf(Pkg("dash", "1"), Pkg("nginx", "2", listOf("newlib")), Pkg("newlib", "1"))
        assertEquals(listOf("dash"), plan(
            closure, mapOf("nginx" to "1", "dash" to "1"), repair = setOf("dash"),
            installedDependencies = mapOf("nginx" to emptyList()), requestedPackages = setOf("dash"),
        ))
    }

    @Test
    fun newlySelectedConsumersPullOnlyTheirActualDependencies() {
        val closure = listOf(
            Pkg("app", "1", listOf("lib (>= 2)")), Pkg("lib", "2", listOf("base")),
            Pkg("base", "1"), Pkg("unused", "1"),
        )
        assertEquals(listOf("app", "lib", "base"), plan(closure, emptyMap(), requestedPackages = setOf("app")))
    }

    @Test
    fun retainsInstalledAlternativeThatAlreadySatisfiesGroup() {
        val closure = listOf(Pkg("front", "2", listOf("a (= 2) | b (>= 1)")), Pkg("a", "2"))
        assertEquals(listOf("front", "a"), plan(closure, mapOf("b" to "1")))
    }

    @Test
    fun impossibleDependenciesFailInsteadOfReturningBrokenPlan() {
        val closure = listOf(Pkg("front", "2", listOf("missing (>= 1)")))
        assertThrows(IllegalStateException::class.java) { plan(closure, emptyMap()) }
    }
}
