package app.dincharya.core

import java.time.Clock
import java.time.DayOfWeek
import java.time.Duration
import java.time.LocalDate
import java.time.OffsetDateTime
import java.time.ZoneId
import java.time.temporal.ChronoUnit
import java.time.temporal.TemporalAdjusters
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.flow

/** Every date of Dincharya is a date in India, also when the phone is set to another zone. */
val IST: ZoneId = ZoneId.of("Asia/Kolkata")

/** The one clock of the app. Screens and data classes take a Clock as a parameter; tests give a fixed one. */
val appClock: Clock = Clock.system(IST)

fun Clock.now(): OffsetDateTime = instant().atZone(IST).toOffsetDateTime()

fun Clock.today(): LocalDate = now().toLocalDate()

/** The time now, and again at each full minute. A screen that shows "now", "over" or "tomorrow" draws itself from this. */
fun Clock.minutes(): Flow<OffsetDateTime> = flow {
    while (true) {
        val now = now()
        emit(now)
        val next = now.truncatedTo(ChronoUnit.MINUTES).plusMinutes(1)
        delay(Duration.between(now(), next).toMillis().coerceAtLeast(0) + 1)
    }
}

fun LocalDate.monday(): LocalDate = with(TemporalAdjusters.previousOrSame(DayOfWeek.MONDAY))

/** How a date is called on a given day. The app writes the words. */
enum class DayName { Yesterday, Today, Tomorrow, Other }

fun LocalDate.seenFrom(today: LocalDate): DayName = when (this) {
    today -> DayName.Today
    today.plusDays(1) -> DayName.Tomorrow
    today.minusDays(1) -> DayName.Yesterday
    else -> DayName.Other
}

enum class Phase { Coming, Now, Over }

/** An entry without an end is over as soon as it has begun. */
fun phase(starts: OffsetDateTime, ends: OffsetDateTime?, now: OffsetDateTime): Phase = when {
    now.isBefore(starts) -> Phase.Coming
    ends != null && now.isBefore(ends) -> Phase.Now
    else -> Phase.Over
}
