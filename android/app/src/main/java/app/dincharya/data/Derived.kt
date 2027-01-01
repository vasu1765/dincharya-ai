package app.dincharya.data

import app.dincharya.core.IST
import java.time.LocalDate
import java.time.OffsetDateTime

// Answers that are made out of other saved answers, and what a new day changes in a saved one.

private fun LocalDate.opens(): OffsetDateTime = atStartOfDay(IST).toOffsetDateTime()

/** Some days out of a longer range, by the rule of the laptop: what began the day before and still runs belongs to it. */
fun Agenda.part(first: LocalDate, last: LocalDate): Agenda {
    val opening = first.opens()
    val closing = last.plusDays(1).opens()
    return copy(
        from = first,
        to = last,
        appointments = appointments.filter {
            it.starts.isBefore(closing) && (!it.starts.isBefore(opening) || it.ends != null && it.ends.isAfter(opening))
        },
    )
}

/** The day out of the month: without the lunar month and the changes, which the month does not have. */
fun PanchangMonth.day(date: LocalDate): PanchangDay? = days.find { it.date == date }?.let { day ->
    PanchangDay(date, place, day.sunrise, day.sunset, day.tithiAtSunrise, null, null, festivals.filter { it.date == date })
}

fun Dashboard.today(date: LocalDate) = Today(date, appointments, more, panchang, routines, bills.on(date), learning, reflection)

/** What came due since the answer is open now, as the laptop counts it. */
fun TodayBills.on(date: LocalDate): TodayBills {
    val (due, later) = coming.partition { it.due.atZoneSameInstant(IST).toLocalDate() <= date }
    return copy(open = open + due, coming = later)
}

fun Bills.on(date: LocalDate): Bills = TodayBills(enabled, open, coming).on(date).let { copy(open = it.open, coming = it.coming) }
