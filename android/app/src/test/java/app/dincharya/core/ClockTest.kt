package app.dincharya.core

import java.time.Clock
import java.time.Instant
import java.time.LocalDate
import java.time.OffsetDateTime
import java.time.ZoneId
import java.time.ZoneOffset
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.flow.take
import kotlinx.coroutines.flow.toList
import kotlinx.coroutines.test.TestScope
import kotlinx.coroutines.test.currentTime
import kotlinx.coroutines.test.runTest
import org.junit.Assert.assertEquals
import org.junit.Test

/** A clock that goes with the virtual time of the test. The phone stands in another zone. */
@OptIn(ExperimentalCoroutinesApi::class)
fun TestScope.testClock(start: String): Clock = object : Clock() {
    private val began = OffsetDateTime.parse(start).toInstant()
    override fun instant(): Instant = began.plusMillis(currentTime)
    override fun getZone(): ZoneId = ZoneOffset.UTC
    override fun withZone(zone: ZoneId?): Clock = this
}

class ClockTest {
    private fun at(text: String) = OffsetDateTime.parse("2027-02-09T$text:00+05:30")

    @Test
    fun `the date is the one of India`() {
        val clock = Clock.fixed(Instant.parse("2026-12-31T18:30:00Z"), ZoneId.of("America/New_York"))
        assertEquals(LocalDate.parse("2027-01-01"), clock.today())
    }

    @Test
    fun `it ticks at each full minute, also over midnight`() = runTest {
        val ticks = testClock("2027-02-09T23:58:40+05:30").minutes().take(3).toList()
        assertEquals(listOf("23:58", "23:59", "00:00"), ticks.map { it.toLocalTime().toString().take(5) })
        assertEquals(LocalDate.parse("2027-02-10"), ticks.last().toLocalDate())
    }

    @Test
    fun `coming, now and over`() {
        assertEquals(Phase.Coming, phase(at("07:30"), at("08:00"), at("07:29")))
        assertEquals(Phase.Now, phase(at("07:30"), at("08:00"), at("07:30")))
        assertEquals(Phase.Over, phase(at("07:30"), at("08:00"), at("08:00")))
        assertEquals(Phase.Over, phase(at("07:30"), null, at("07:30")))
        val night = OffsetDateTime.parse("2027-02-10T01:00:00+05:30")
        assertEquals(Phase.Now, phase(at("23:00"), night, at("23:59")))
    }

    @Test
    fun `names of days and the Monday of a week`() {
        val eve = LocalDate.parse("2026-12-31")
        assertEquals(DayName.Tomorrow, eve.plusDays(1).seenFrom(eve))
        assertEquals(DayName.Yesterday, eve.seenFrom(eve.plusDays(1)))
        assertEquals(DayName.Today, eve.seenFrom(eve))
        assertEquals(DayName.Other, eve.plusDays(2).seenFrom(eve))
        assertEquals(LocalDate.parse("2026-12-28"), eve.monday())
        assertEquals(LocalDate.parse("2026-12-28"), LocalDate.parse("2026-12-28").monday())
    }
}
