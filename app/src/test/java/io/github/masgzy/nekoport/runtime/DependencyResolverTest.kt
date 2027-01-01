package io.github.masgzy.nekoport.runtime

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Test

class DependencyResolverTest {
    private data class Pkg(val name: String, val version: String = "1", val depends: List<String> = emptyList())

    private fun resolve(vararg packages: Pkg, roots: List<String> = listOf("app")): List<Pkg> =
        DependencyResolver.resolve(packages.associateBy { it.name }, roots, Pkg::version, Pkg::depends)

    @Test
    fun preservesAlternativesAfterFirstParenthesisAndChecksEachVersion() {
        val app = Pkg("app", depends = listOf("first (>= 2) | fallback (= 3)"))
        val fallback = Pkg("fallback", "3")
        assertEquals(listOf(app, fallback), resolve(app, Pkg("first", "1"), fallback))
        assertEquals(listOf(app, fallback), resolve(app, fallback))
    }

    @Test
    fun prefersFirstAvailableSatisfyingAlternative() {
        val app = Pkg("app", depends = listOf("first (>= 2) | fallback"))
        val first = Pkg("first", "2")
        assertEquals(listOf(app, first), resolve(app, first, Pkg("fallback")))
    }

    @Test
    fun breadthFirstDeduplicatesRootsSharedDependenciesAndCycles() {
        val app = Pkg("app", depends = listOf("left", "right"))
        val left = Pkg("left", depends = listOf("shared"))
        val right = Pkg("right", depends = listOf("shared", "app"))
        val shared = Pkg("shared", depends = listOf("left"))
        assertEquals(listOf(app, left, right, shared), resolve(app, left, right, shared, roots = listOf("app", "app")))
        assertEquals(emptyList<Pkg>(), resolve(app, roots = emptyList()))
        assertEquals(listOf(right, app, shared, left), resolve(app, left, right, shared, roots = listOf("right", "app")))
    }

    @Test
    fun missingRootsDependenciesAndVersionMismatchesFailWithContext() {
        fails("missing") { resolve(roots = listOf("missing")) }
        fails("app", "missing") { resolve(Pkg("app", depends = listOf("missing"))) }
        fails("app", "lib (>= 2) | other") {
            resolve(Pkg("app", depends = listOf("lib (>= 2) | other")), Pkg("lib", "1"))
        }
    }

    @Test
    fun malformedRootVersionIsRejectedEvenWithoutDependencies() {
        fails("app", "bad") { resolve(Pkg("app", "bad")) }
        fails("app") { resolve(Pkg("app", "")) }
    }

    @Test
    fun incompatibleCrossBranchConstraintsNeverReturnBadClosure() {
        fails("right", "lib (<< 2)") {
            resolve(
                Pkg("app", depends = listOf("left", "right")),
                Pkg("left", depends = listOf("lib (>= 2)")),
                Pkg("right", depends = listOf("lib (<< 2)")),
                Pkg("lib", "2"),
            )
        }
    }

    @Test
    fun supportsAllOperatorsWithDebianOrdering() {
        val versions = mapOf("lib" to "1:2.0~rc1-3")
        for (group in listOf("lib", "lib (>> 99)", "lib (>= 1:2.0~rc1-3)",
            "lib (= 1:2.0~rc1-03)", "lib (<= 1:2.0~rc1-3)", "lib (<< 1:2.0)")) {
            assertTrue(group, DependencyResolver.isSatisfied(group, versions))
        }
        for (group in listOf("lib (<< 99)", "lib (>> 1:2.0)", "lib (= 1:2.0)",
            "lib (>= 1:2.0)", "lib (<= 99)", "missing")) {
            assertFalse(group, DependencyResolver.isSatisfied(group, versions))
        }
    }

    @Test
    fun effectiveInstalledVersionsMustSatisfyEveryParentGroup() {
        val groups = listOf("lib (>= 2) | alternate (= 7)", "lib (>= 3)")
        val old = mapOf("lib" to "2", "alternate" to "7")
        assertTrue(DependencyResolver.isSatisfied(groups[0], old))
        assertFalse(DependencyResolver.isSatisfied(groups[1], old))
        assertTrue(groups.all { DependencyResolver.isSatisfied(it, old + ("lib" to "3")) })
        assertTrue(DependencyResolver.isSatisfied("absent (>= 1) | alternate (= 7)", old))
        assertFalse(DependencyResolver.isSatisfied("absent | missing", old))
    }

    @Test
    fun unsupportedOrMalformedSyntaxFailsEvenInUnchosenAlternative() {
        for (group in listOf("", "lib |", "| lib", "lib (> 1)", "lib (!= 1)",
            "lib:any", "lib [arm64]", "lib <profile>", "lib, other", "lib (>=)",
            "lib (>= 1) trailing", "lib | other (>= bad)")) {
            fails(group) { DependencyResolver.isSatisfied(group, mapOf("lib" to "2")) }
            fails("app", group) { resolve(Pkg("app", depends = listOf(group)), Pkg("lib", "2")) }
        }
        fails("lib", "not-a-version") {
            DependencyResolver.isSatisfied("lib", mapOf("lib" to "not-a-version"))
        }
    }

    private fun fails(vararg context: String, block: () -> Unit) {
        try {
            block()
            fail("Expected IllegalStateException")
        } catch (error: IllegalStateException) {
            for (text in context) assertTrue("Missing '$text' in '${error.message}'", error.message.orEmpty().contains(text))
        }
    }
}
