package io.github.masgzy.nekoport.runtime

import org.junit.Assert.*
import org.junit.Test

class DebianControlTest {
    @Test
    fun unfoldsAlternativesAndPreservesAllDependencyGroups() {
        val fields = DebianControl.paragraphs(
            "Package: app\nVersion: 1\nDepends: first (>= 2)\n | fallback (= 3),\n last\nPre-Depends: dash,\n\tlib (>= 1)\n",
        ).single()
        assertEquals("first (>= 2) | fallback (= 3), last", fields["Depends"])
        assertEquals("dash, lib (>= 1)", fields["Pre-Depends"])
        assertFalse(DependencyResolver.isSatisfied(fields.getValue("Depends").substringAfter(','), emptyMap()))
    }

    @Test
    fun acceptsCrLfAndFinalParagraphWithoutBlankLine() {
        val paragraphs = DebianControl.paragraphs("Package: a\r\nVersion: 1\r\n\r\nPackage: b\r\nVersion: 2").toList()
        assertEquals(listOf("a", "b"), paragraphs.map { it["Package"] })
    }

    @Test
    fun descriptionContinuationDoesNotBecomeDependency() {
        val fields = DebianControl.paragraphs("Package: a\nDescription: hi\n continued\n .\n more\nDepends: b\n").single()
        assertEquals("hi continued . more", fields["Description"])
        assertEquals("b", fields["Depends"])
    }

    @Test
    fun fieldNamesAreCaseInsensitiveIncludingDuplicateDetection() {
        val fields = DebianControl.paragraphs("package: app\nversion: 1\ndepends: lib\npre-depends: dash").single()
        assertEquals("app", fields["Package"])
        assertEquals("lib", fields["Depends"])
        assertEquals("dash", fields["Pre-Depends"])
        assertThrows(IllegalStateException::class.java) {
            DebianControl.paragraphs("Package: app\npackage: other").toList()
        }
    }

    @Test
    fun malformedOrAmbiguousControlInputFailsClosed() {
        for (text in listOf(" orphan", "Package a", ": value", "Bad Field: value", "Package: a\nPackage: b")) {
            assertThrows(IllegalStateException::class.java) { DebianControl.paragraphs(text).toList() }
        }
    }
}
