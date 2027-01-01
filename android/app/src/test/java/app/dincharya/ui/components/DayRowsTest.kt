package app.dincharya.ui.components

import app.dincharya.ui.components.DayRow.Earlier
import app.dincharya.ui.components.DayRow.Event
import app.dincharya.ui.components.DayRow.NightEnd
import app.dincharya.ui.components.DayRow.Now
import app.dincharya.ui.components.DayRow.Sunrise
import app.dincharya.ui.components.DayRow.Sunset
import java.time.LocalDate
import java.time.LocalTime
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/** The order of a day and its night, without drawing. */
class DayRowsTest {
    private val day = LocalDate.of(2027, 3, 4)
    private val sun = SunTimes(LocalTime.of(6, 44), LocalTime.of(18, 23))
    private fun at(text: String) = day.atTime(LocalTime.parse(text))
    private fun event(name: String, from: String, to: String? = null) = DayEvent(name, name, at(from), to?.let(::at))
    private val events = listOf(
        event("Yoga", "06:00", "06:45"), event("Call", "09:30", "10:00"), event("Plumber", "13:00"),
        event("Walk", "17:30", "18:10"), event("Study", "19:00", "19:45"),
    )

    /** A short form: night in brackets. */
    private fun short(rows: List<DayRow>) = rows.joinToString(" ") {
        val name = when (it) {
            is Earlier -> "earlier${it.count}"
            is Sunrise -> "rise"
            is Sunset -> "set"
            is Now -> "now"
            is Event -> it.event.title + if (it.over) "-" else ""
            NightEnd -> "end"
        }
        if (it.night) "($name)" else name
    }

    private fun rows(now: String?, earlier: Boolean? = null, sun: SunTimes? = this.sun, events: List<DayEvent> = this.events) =
        short(dayRows(day, events, sun, now?.let(::at), earlier))

    @Test
    fun `the calendar shows the whole day`() {
        assertEquals("(Yoga-) rise Call- now Plumber Walk (set) (Study) (end)", rows("12:10"))
        assertEquals("(Yoga) rise Call Plumber Walk (set) (Study) (end)", rows(null))
    }

    @Test
    fun `Today folds what is over and keeps only the sun ahead`() {
        assertEquals("earlier2 now Plumber Walk (set) (Study) (end)", rows("12:10", false))
        assertEquals("earlier2 (Yoga-) rise Call- now Plumber Walk (set) (Study) (end)", rows("12:10", true))
        assertEquals("(now) (Yoga) rise Call Plumber Walk (set) (Study) (end)", rows("05:00", false))
        assertEquals("earlier5 (now) (end)", rows("20:30", false))
    }

    @Test
    fun `what runs now stands above the line and is not over`() {
        assertEquals("earlier1 Call now Plumber Walk (set) (Study) (end)", rows("09:45", false))
        assertEquals("earlier2 now Plumber Walk (set) (Study) (end)", rows("13:00", false))
        assertTrue(event("Plumber", "13:00").isOver(at("13:01")))
        assertFalse(event("Plumber", "13:00").isOver(at("13:00")))
    }

    @Test
    fun `without the sun there is no line and no night`() {
        assertEquals("Yoga- Call- now Plumber Walk Study", rows("12:10", sun = null))
        assertEquals("Yoga- Call- now Plumber Walk (set) (Study) (end)", rows("12:10", sun = SunTimes(null, LocalTime.of(18, 23))))
    }

    @Test
    fun `another day has no now, and a past one is over`() {
        val next = day.plusDays(1).atTime(8, 0)
        assertEquals("(Yoga-) rise Call- Plumber- Walk- (set) (Study-) (end)", short(dayRows(day, events, sun, next, null)))
    }

    @Test
    fun `an entry of the evening before stands first, at night`() {
        val night = DayEvent("Train", "Train", day.minusDays(1).atTime(23, 30), at("05:30"))
        assertEquals("(Train) rise (set) (end)", rows(null, events = listOf(night)))
        assertEquals("(Train) rise", short(dayRows(day, listOf(night), SunTimes(sun.sunrise, null), null, null)))
    }
}
