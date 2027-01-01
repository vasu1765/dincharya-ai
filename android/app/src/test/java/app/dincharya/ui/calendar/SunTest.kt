package app.dincharya.ui.calendar

import app.dincharya.ui.components.SunTimes
import java.time.LocalTime
import java.time.OffsetDateTime
import org.junit.Assert.assertEquals
import org.junit.Test

/** The app and Telegram name the same minute. */
class SunTest {
    @Test
    fun sunriseAndSunsetGoToTheNearestMinute() {
        assertEquals(
            SunTimes(LocalTime.of(7, 14), LocalTime.of(17, 35)),
            sun(OffsetDateTime.parse("2027-01-01T07:13:49+05:30"), OffsetDateTime.parse("2027-01-01T12:05:29Z")),
        )
        assertEquals(SunTimes(null, null), sun(null, null))
    }
}
