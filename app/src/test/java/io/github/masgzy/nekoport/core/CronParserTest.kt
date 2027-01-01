package io.github.masgzy.nekoport.core

import java.util.Calendar
import java.util.Locale
import java.util.TimeZone
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class CronParserTest {
    private val utc = TimeZone.getTimeZone("UTC")

    @Test
    fun singleValuesDoNotExpandToFieldMaximums() {
        val schedule = parse("5 8 12 3 2")

        assertEquals(setOf(5), schedule.minutes)
        assertEquals(setOf(8), schedule.hours)
        assertEquals(setOf(12), schedule.daysOfMonth)
        assertEquals(setOf(3), schedule.months)
        assertEquals(setOf(2), schedule.daysOfWeek)
        assertFalse(schedule.domWildcard)
        assertFalse(schedule.dowWildcard)
    }

    @Test
    fun listsContainOnlyTheirExplicitValues() {
        val schedule = parse("5,20 8,17 1,15 2,10 1,5")

        assertEquals(setOf(5, 20), schedule.minutes)
        assertEquals(setOf(8, 17), schedule.hours)
        assertEquals(setOf(1, 15), schedule.daysOfMonth)
        assertEquals(setOf(2, 10), schedule.months)
        assertEquals(setOf(1, 5), schedule.daysOfWeek)
    }

    @Test
    fun namedMonthsAndWeekdaysAreSingleValues() {
        val schedule = parse("0 9 * MAY TUE")

        assertEquals(setOf(5), schedule.months)
        assertEquals(setOf(2), schedule.daysOfWeek)
    }

    @Test
    fun namedListsAndSundayAliasRemainSupported() {
        val schedule = parse("0 9 * JAN,JUL MON,WED,7")

        assertEquals(setOf(1, 7), schedule.months)
        assertEquals(setOf(1, 3, 0), schedule.daysOfWeek)
        assertEquals(setOf(0), parse("0 9 * * SUN").daysOfWeek)
    }

    @Test
    fun explicitStartStepExtendsToFieldMaximum() {
        assertEquals(setOf(0, 30), parse("0/30 * * * *").minutes)
        assertEquals(setOf(5, 25, 45), parse("5/20 * * * *").minutes)
        assertEquals((5..59).toSet(), parse("5/1 * * * *").minutes)
    }

    @Test
    fun wildcardAndRangeStepsRemainSupported() {
        val schedule = parse("*/20 8-17/3 * JAN-JUL/3 MON-FRI/2")

        assertEquals(setOf(0, 20, 40), schedule.minutes)
        assertEquals(setOf(8, 11, 14, 17), schedule.hours)
        assertEquals(setOf(1, 4, 7), schedule.months)
        assertEquals(setOf(1, 3, 5), schedule.daysOfWeek)
        assertEquals(setOf(5, 15, 25), parse("5-25/10 * * * *").minutes)
    }

    @Test
    fun listsCanMixSingleValuesAndSteps() {
        assertEquals(setOf(5, 10, 40), parse("5,10/30 * * * *").minutes)
    }

    @Test(timeout = 1000)
    fun veryLargePositiveStepsDoNotOverflow() {
        val maxStep = Int.MAX_VALUE

        assertEquals(setOf(30), parse("30/$maxStep * * * *").minutes)
        assertEquals(setOf(1), parse("1-59/$maxStep * * * *").minutes)
        assertEquals(setOf(0), parse("*/$maxStep * * * *").minutes)
        assertEquals(setOf(1), parse("0 0 */$maxStep * *").daysOfMonth)
    }

    @Test
    fun nonPositiveStepsAreRejected() {
        assertNull(CronParser.parse("0/0 * * * *"))
        assertNull(CronParser.parse("0/-1 * * * *"))
    }

    @Test
    fun matchesOnlyOneMinutePerDayForDailySchedule() {
        val start = time(2026, 6, 1)
        val matchingMinutes = (0 until 24 * 60).filter { minute ->
            CronParser.matches("5 8 * * *", start + minute * 60_000L, utc)
        }

        assertEquals(listOf(8 * 60 + 5), matchingMinutes)
        assertTrue(CronParser.matches("5 8 * * *", time(2026, 6, 1, 8, 5) + 59_999, utc))
        assertFalse(CronParser.matches("5 8 * * *", time(2026, 6, 1, 8, 6), utc))
    }

    @Test
    fun nextFireAdvancesToTheNextDayAfterTheDailyMinute() {
        val expression = "5 8 * * *"
        val first = time(2026, 6, 1, 8, 5)
        val second = time(2026, 6, 2, 8, 5)

        assertEquals(first, CronParser.nextFire(expression, first - 1, utc))
        assertEquals(second, CronParser.nextFire(expression, first, utc))
        assertEquals(second, CronParser.nextFire(expression, first + 30_000, utc))
        assertEquals(time(2026, 6, 3, 8, 5), CronParser.nextFire(expression, second, utc))
    }

    private fun parse(expression: String): CronParser.Schedule {
        val schedule = CronParser.parse(expression)
        assertNotNull("Expected a valid cron expression: $expression", schedule)
        return requireNotNull(schedule)
    }

    private fun time(year: Int, month: Int, day: Int, hour: Int = 0, minute: Int = 0): Long {
        return Calendar.getInstance(utc, Locale.US).apply {
            clear()
            set(year, month - 1, day, hour, minute, 0)
        }.timeInMillis
    }
}
