package app.dincharya.ui.areas

import androidx.annotation.StringRes
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import app.dincharya.R
import app.dincharya.core.DayName
import app.dincharya.core.monday
import app.dincharya.core.seenFrom
import app.dincharya.data.AppData
import app.dincharya.data.Loaded
import app.dincharya.data.Today
import app.dincharya.data.TodayBills
import app.dincharya.data.TodayLearning
import app.dincharya.data.TodayRoutines
import app.dincharya.ui.components.AMOUNT
import app.dincharya.ui.components.HIDDEN
import app.dincharya.ui.components.Part
import app.dincharya.ui.components.words
import app.dincharya.ui.inIndia
import java.time.LocalDate
import java.time.LocalDateTime
import java.time.temporal.ChronoUnit

/** The time of an answer that is not fresh. What was open, paid or running then may have changed: it is said with this time. */
fun Loaded<*>.savedAsOf(): LocalDateTime? = asOf?.takeIf { saved }?.inIndia()

/** "… · as of 8:10 AM", or only the text when it is fresh. */
@Composable
fun String.asOf(time: LocalDateTime?, today: LocalDate): String =
    if (time == null) this else this + " · " + stringResource(R.string.as_of, words().moment(time, today))

/** True when "Show bill amounts" is off. */
@Composable
fun hidesAmounts(data: AppData): Boolean {
    val shown by data.choices.showAmounts.collectAsStateWithLifecycle()
    return !shown
}

/** A name that the owner typed with an amount in it. */
internal fun String.hidingAmounts(hidden: Boolean) = if (hidden) AMOUNT.replace(this, HIDDEN) else this

/**
 * What a part says on Today and in Areas, as in the morning message. An empty list: the part is off.
 * [asOf] is [savedAsOf] of the answer. [hideAmounts]: "Show bill amounts" is off.
 */
@Composable
fun Today.facts(part: Part, today: LocalDate, asOf: LocalDateTime? = null, hideAmounts: Boolean = false): List<String> = when (part) {
    Part.Learning -> if (learning.enabled) listOf(learningFact(learning)) else emptyList()
    Part.Routines -> if (routines.enabled) listOf(routinesFact(routines, today)) else emptyList()
    Part.Bills -> if (bills.enabled) billFacts(bills, today, asOf, hideAmounts) else emptyList()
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
private fun billFacts(bills: TodayBills, today: LocalDate, asOf: LocalDateTime?, hidden: Boolean): List<String> {
    val words = words()
    val open = bills.open.sortedBy { it.due }.distinctBy { it.billId }.map { bill ->
        val day = bill.due.inIndia().toLocalDate()
        if (day < today) stringResource(R.string.areas_open_since, bill.name.hidingAmounts(hidden), words.shortDay(day)) else "${bill.name.hidingAmounts(hidden)} ${stringResource(R.string.due_today)}"
    }
    val tomorrow = bills.coming
        .filter { bill -> bill.due.inIndia().toLocalDate().seenFrom(today) == DayName.Tomorrow && bills.open.none { it.billId == bill.billId } }
        .map { "${it.name.hidingAmounts(hidden)} ${stringResource(R.string.due_tomorrow)}" }
    val lines = (open + tomorrow).ifEmpty { listOf(stringResource(noOpenBill(asOf))) }
    return lines.dropLast(1) + lines.last().asOf(asOf, today)
}

@StringRes
internal fun noOpenBill(asOf: LocalDateTime?) = if (asOf == null) R.string.areas_no_open_bill else R.string.areas_no_bill_was_open

/** The line of Today about bills whose date has passed: "Rent was due 3 days ago". Null: none. */
@Composable
fun TodayBills.overdue(today: LocalDate, asOf: LocalDateTime? = null, hideAmounts: Boolean = false): String? {
    val late = open.sortedBy { it.due }.distinctBy { it.billId }.map { it to it.due.inIndia().toLocalDate() }.filter { it.second < today }
    if (!enabled || late.isEmpty()) return null
    val (oldest, day) = late.first()
    val days = ChronoUnit.DAYS.between(day, today).toInt()
    val line = if (late.size == 1) "${oldest.name.hidingAmounts(hideAmounts)} ${pluralStringResource(R.plurals.was_due, days, days)}"
    else pluralStringResource(R.plurals.areas_bills_overdue, late.size, late.size)
    return line.asOf(asOf, today)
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
