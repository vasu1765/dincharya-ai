package app.dincharya.ui.areas

import androidx.compose.runtime.Composable
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import app.dincharya.R
import app.dincharya.core.DayName
import app.dincharya.core.monday
import app.dincharya.core.seenFrom
import app.dincharya.data.Today
import app.dincharya.data.TodayBills
import app.dincharya.data.TodayLearning
import app.dincharya.data.TodayRoutines
import app.dincharya.ui.components.Part
import app.dincharya.ui.components.words
import app.dincharya.ui.inIndia
import java.time.LocalDate

/** What a part says on Today and in Areas, as in the morning message. An empty list: the part is off. */
@Composable
fun Today.facts(part: Part, today: LocalDate): List<String> = when (part) {
    Part.Learning -> if (learning.enabled) listOf(learningFact(learning)) else emptyList()
    Part.Routines -> if (routines.enabled) listOf(routinesFact(routines, today)) else emptyList()
    Part.Bills -> if (bills.enabled) billFacts(bills, today) else emptyList()
    Part.Reflection -> reflection.time?.let { listOf(stringResource(R.string.areas_question_at, words().time(it))) } ?: emptyList()
}

@Composable
private fun learningFact(learning: TodayLearning): String {
    val next = learning.next.firstOrNull()
    return when {
        learning.revisionDue > 0 -> pluralStringResource(R.plurals.areas_revision_due, learning.revisionDue, learning.revisionDue)
        next != null -> stringResource(R.string.areas_next_topic, next.topic)
        else -> stringResource(R.string.areas_no_revision)
    }
}

@Composable
private fun routinesFact(routines: TodayRoutines, today: LocalDate): String {
    if (routines.items.isEmpty()) return stringResource(R.string.areas_no_routines)
    val counts = routines.items.map { stringResource(R.string.areas_routine_count, it.name, it.markedDays, it.goalDays) }.joinToString(" · ")
    return "${weekName(routines.weekStart, today) ?: weekRange(routines.weekStart)}: $counts"
}

/** One line for each bill: its oldest open date, or that it is due tomorrow. */
@Composable
private fun billFacts(bills: TodayBills, today: LocalDate): List<String> {
    val words = words()
    val open = bills.open.sortedBy { it.due }.distinctBy { it.billId }.map { bill ->
        val day = bill.due.inIndia().toLocalDate()
        if (day < today) stringResource(R.string.areas_open_since, bill.name, words.shortDay(day)) else "${bill.name} ${stringResource(R.string.due_today)}"
    }
    val tomorrow = bills.coming
        .filter { bill -> bill.due.inIndia().toLocalDate().seenFrom(today) == DayName.Tomorrow && bills.open.none { it.billId == bill.billId } }
        .map { "${it.name} ${stringResource(R.string.due_tomorrow)}" }
    return (open + tomorrow).ifEmpty { listOf(stringResource(R.string.areas_no_open_bill)) }
}

/** "This week", "Last week", or null for an older one out of a saved answer. */
@Composable
fun weekName(monday: LocalDate, today: LocalDate): String? = when (monday) {
    today.monday() -> stringResource(R.string.areas_this_week)
    today.monday().minusWeeks(1) -> stringResource(R.string.areas_last_week)
    else -> null
}

/** 22 to 28 Feb, or with [weekdays] Mon 1 to Sun 7 Mar */
@Composable
private fun weekRange(monday: LocalDate, weekdays: Boolean = false): String {
    val words = words()
    val sunday = monday.plusDays(6)
    val first = if (monday.month == sunday.month) "${monday.dayOfMonth}" else words.shortDay(monday)
    val last = words.shortDay(sunday)
    return if (weekdays) stringResource(R.string.from_to, "${words.shortWeekday(monday)} $first", "${words.shortWeekday(sunday)} $last")
    else stringResource(R.string.from_to, first, last)
}

/** This week · Mon 1 to Sun 7 Mar */
@Composable
fun weekTitle(monday: LocalDate, today: LocalDate): String =
    listOfNotNull(weekName(monday, today), weekRange(monday, weekdays = monday == today.monday())).joinToString(" · ")
