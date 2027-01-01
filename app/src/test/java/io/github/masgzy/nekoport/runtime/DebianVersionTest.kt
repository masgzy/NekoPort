package io.github.masgzy.nekoport.runtime

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Test

class DebianVersionTest {
    @Test
    fun comparesEpochBeforeUpstreamAndRevision() {
        less("99.0-99", "1:1.0-1")
        less("2:999", "10:1")
        less("99999999999999999999:99", "100000000000000000000:1")
        equal("0001:1.0", "1:1.0-0")
        equal("0:1.0", "1.0")
    }

    @Test
    fun tildeSortsBeforeEndAndLettersBeforePunctuation() {
        val ordered = listOf("1.0~~", "1.0~rc1", "1.0", "1.0a", "1.0z", "1.0+", "1.0.")
        ordered.zipWithNext().forEach { (a, b) -> less(a, b) }
        less("1.0-1~bpo1", "1.0-1")
        less("1.0-1", "1.0-1+b1")
        less("1.0A", "1.0a")
    }

    @Test
    fun numericRunsHaveUnlimitedLengthAndIgnoreLeadingZeroes() {
        equal("1.00000000000000000000000000000002", "1.2")
        less("1.99999999999999999999999999999999", "1.100000000000000000000000000000000")
        less("1.9", "1.10")
        equal("1.0", "1.00-000")
        less("1.0-9", "1.0-10")
        less("1.0a9", "1.0a10")
        less("1.0a", "1.0a1")
    }

    @Test
    fun splitsRevisionAtLastDash() {
        less("1.0-1-2", "1.0-1-10")
        less("1:2:3-1", "1:2:4-1")
        equal("1.0", "1.0-0")
    }

    @Test
    fun rejectsMalformedVersions() {
        for (value in listOf("", "abc", "1:", ":1", "x:1", "1-", "1_0", "1 0", "1-1:2")) {
            try {
                DebianVersion.compare(value, "1")
                fail("Accepted invalid version '$value'")
            } catch (_: IllegalArgumentException) {
                // Expected.
            }
        }
    }

    private fun less(a: String, b: String) {
        assertTrue("$a < $b", DebianVersion.compare(a, b) < 0)
        assertTrue("$b > $a", DebianVersion.compare(b, a) > 0)
    }

    private fun equal(a: String, b: String) {
        assertEquals(0, DebianVersion.compare(a, b))
        assertEquals(0, DebianVersion.compare(b, a))
    }
}
