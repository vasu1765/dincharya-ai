package app.dincharya.ui.calendar

import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyListScope
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import app.dincharya.R
import app.dincharya.core.monday
import app.dincharya.core.now
import app.dincharya.data.Agenda
import app.dincharya.data.AppData
import app.dincharya.data.Appointment
import app.dincharya.data.Loaded
import app.dincharya.data.ReminderState
import app.dincharya.data.Schedule
import app.dincharya.data.ScheduleKind
import app.dincharya.data.ScheduleState
import app.dincharya.data.Schedules
import app.dincharya.data.Today
import app.dincharya.ui.Navigator
import app.dincharya.ui.Routes
import app.dincharya.ui.areas.hidesAmounts
import app.dincharya.ui.areas.hidingAmounts
import app.dincharya.ui.change.ADD_END
import app.dincharya.ui.change.AddButton
import app.dincharya.ui.change.ChangedDateLine
import app.dincharya.ui.change.ScheduleActions
import app.dincharya.ui.change.ScheduleModel
import app.dincharya.ui.change.changingSchedule
import app.dincharya.ui.change.scheduleModel
import app.dincharya.ui.components.AppIcon
import app.dincharya.ui.components.AppText
import app.dincharya.ui.components.EmptyText
import app.dincharya.ui.components.FactRow
import app.dincharya.ui.components.LIST_END
import app.dincharya.ui.components.Part
import app.dincharya.ui.components.PartRow
import app.dincharya.ui.components.PartTopBar
import app.dincharya.ui.components.ScheduleRow
import app.dincharya.ui.components.Screen
import app.dincharya.ui.components.SectionTitle
import app.dincharya.ui.components.TitleAndLines
import app.dincharya.ui.components.rememberNow
import app.dincharya.ui.components.words
import app.dincharya.ui.inIndia
import app.dincharya.ui.loaded
import app.dincharya.ui.screenState
import java.time.LocalDate
import java.time.LocalDateTime
import java.time.OffsetDateTime

// -- all schedules ----------------------------------------------------------------------------------------------------

/** Everything that is planned, the next date first. */
@Composable
fun SchedulesScreen(data: AppData, nav: Navigator) {
    val now = rememberNow(data.clock)
    val answer = loaded(data) { data.repository.schedules() }.value.hidingAmounts(hidesAmounts(data))
    var title by rememberSaveable { mutableStateOf("") }
    Screen(
        { PartTopBar(stringResource(R.string.schedules), onBack = nav::back) }, answer.screenState(), now.toLocalDate(),
        data.repository::refresh, { nav.open(Routes.CONNECTION) }, add = { AddButton { nav.open(Routes.newSchedule()) } },
    ) { all ->
        LazyColumn(Modifier.fillMaxSize(), contentPadding = ADD_END) {
            if (all.schedules.isNotEmpty()) item("find") { FindField(title) { title = it } }
            schedules(all, now, title.trim()) { nav.open(Routes.schedule(it)) }
        }
    }
}

@Composable
private fun FindField(title: String, onTitle: (String) -> Unit) {
    val label = stringResource(R.string.find_title)
    OutlinedTextField(
        title, onTitle, Modifier.fillMaxWidth().padding(16.dp, 8.dp).semantics { contentDescription = label },
        textStyle = MaterialTheme.typography.bodyLarge, placeholder = { AppText(label) }, leadingIcon = { AppIcon(R.drawable.search) },
        singleLine = true, shape = MaterialTheme.shapes.medium,
    )
}

private fun Loaded<Schedules>.hidingAmounts(hidden: Boolean) =
    if (!hidden) this else copy(data = data?.let { all -> all.copy(schedules = all.schedules.map { it.copy(title = it.title.hidingAmounts(true)) }) })

private enum class Group(val title: Int) {
    Week(R.string.group_this_week), Later(R.string.group_later), Paused(R.string.paused), NoDate(R.string.no_date_yet);

    companion object {
        fun of(one: Schedule, today: LocalDate) = when {
            one.state == ScheduleState.Paused -> Paused
            one.next == null -> NoDate
            one.next.inIndia().toLocalDate() <= today.monday().plusDays(6) -> Week
            else -> Later
        }
    }
}

private fun LazyListScope.schedules(all: Schedules, now: LocalDateTime, title: String, onOpen: (String) -> Unit) {
    val found = all.schedules.filter { it.title.contains(title, ignoreCase = true) }
    if (all.schedules.isEmpty()) item("empty") {
        EmptyText(stringResource(R.string.no_schedules), example = "Schedule Walk every day at 6:30 AM")
    } else if (found.isEmpty()) item("not found") { Sentence(stringResource(R.string.no_such_title, title)) }
    val groups = found.groupBy { Group.of(it, now.toLocalDate()) }
    for (group in Group.entries) groups[group]?.let { some ->
        item(group.name) { SectionTitle(stringResource(group.title)) }
        items(some.sortedBy { it.next }, Schedule::id) { ScheduleRow(it.title, lines(it, now), { onOpen(it.id) }) }
    }
    if (all.more) item("more") { Sentence(stringResource(R.string.more_schedules)) }
}

/** The repeat, then the next date with the reminders. Of a paused one only the title is known. */
@Composable
private fun lines(one: Schedule, now: LocalDateTime): List<String> {
    if (one.state == ScheduleState.Paused) return listOf(stringResource(R.string.paused))
    val next = one.next?.inIndia()?.let { at ->
        val day = words().relative(at.toLocalDate(), now.toLocalDate())
        when {
            at < now -> stringResource(R.string.last_known_date, day)        // saved a while ago
            one.kind == ScheduleKind.Once -> day.capital()
            else -> stringResource(R.string.next_date, day)
        }
    }
    return listOfNotNull(one.repeatText, listOfNotNull(next, one.remindersBefore?.let { reminders(it) }).joinToString(" · ").ifEmpty { null })
}

private fun String.capital() = replaceFirstChar(Char::titlecase)

/** "15 min before, at start": in the order in which they come. */
@Composable
internal fun reminders(minutes: List<Int>) =
    if (minutes.isEmpty()) stringResource(R.string.no_reminder) else minutes.sortedDescending().map { before(it) }.joinToString(", ")

@Composable
private fun before(minutes: Int): String = when {
    minutes == 0 -> stringResource(R.string.at_start)
    minutes % 1440 == 0 -> stringResource(R.string.time_before, pluralStringResource(R.plurals.days_long, minutes / 1440, minutes / 1440))
    else -> stringResource(R.string.time_before, words().duration(minutes))
}

// -- one schedule -----------------------------------------------------------------------------------------------------

/** One schedule with its reminders and what can be done with it. [starts]: the date that was opened; else the next one. */
@Composable
fun ScheduleScreen(data: AppData, nav: Navigator, id: String, starts: OffsetDateTime? = null) {
    val now = rememberNow(data.clock)
    val today = now.toLocalDate()
    val hide = hidesAmounts(data)
    val exact by loaded(data) { data.repository.schedules() }
    val answer = exact.hidingAmounts(hide)
    val dates by loaded(data, today) { data.repository.agenda(today.minusDays(1), today.plusDays(40)) }
    val parts by loaded(data) { data.repository.today() }
    val model = scheduleModel(data)
    val chosen = starts ?: answer.data?.schedules?.find { it.id == id }?.next
    val day = chosen?.inIndia()?.toLocalDate()
    // a date far ahead is not among the next 40 days
    val far = if (day == null || day in today.minusDays(1)..today.plusDays(40)) null else loaded(data, day) { data.repository.agenda(day) }.value.data
    if (changingSchedule(model, exact.data?.schedules?.find { it.id == id }, hide, today, nav)) return
    val title = answer.data?.schedules?.find { it.id == id }?.title ?: stringResource(R.string.schedules)
    Screen(
        { PartTopBar(title, onBack = nav::back) }, answer.screenState(), today, data.repository::refresh, { nav.open(Routes.CONNECTION) },
    ) { all ->
        val one = all.schedules.find { it.id == id }
        LazyColumn(Modifier.fillMaxSize(), contentPadding = LIST_END) {
            if (one == null) {
                item("gone") { Sentence(stringResource(R.string.schedule_gone)) }
                schedules(all, now, "") { nav.open(Routes.schedule(it)) }
            } else {
                item("facts") { Facts(one, now) }
                val near = dates.data
                if (near != null) nearDates(one, near, today, model)
                else if (!dates.loading && one.state == ScheduleState.Active) item("no dates") { Sentence(stringResource(R.string.dates_not_known)) }
                item("part") { parts.data?.let { part -> exact.data?.schedules?.find { it.id == id }?.let { PartOf(it, part, dates.data, nav, hide) } } }
                val date = (far ?: near)?.appointments?.find { it.scheduleId == id && chosen != null && it.starts.isEqual(chosen) }
                item("actions") { ScheduleActions(model, exact.data?.schedules?.find { it.id == id } ?: one, date, data.clock.now(), nav) }
            }
        }
    }
}

@Composable
private fun Facts(one: Schedule, now: LocalDateTime) {
    val words = words()
    if (one.state == ScheduleState.Paused) return Sentence(stringResource(R.string.paused))
    one.repeatText?.let { AppText(it, Modifier.padding(start = 16.dp, top = 12.dp, end = 16.dp).semantics { heading() }, MaterialTheme.typography.titleLarge) }
    val minutes = one.durationMinutes
    if (one.time != null && minutes != null) AppText(
        stringResource(R.string.from_to, words.time(one.time), words.time(one.time.plusMinutes(minutes.toLong()))), Modifier.padding(horizontal = 16.dp),
    )
    Spacer(Modifier.height(12.dp))
    val next = one.next?.inIndia()
    FactRow(
        stringResource(R.string.fact_next),
        when {
            next == null -> stringResource(R.string.no_date_yet)
            next < now -> stringResource(R.string.last_known_date, words.relative(next.toLocalDate(), now.toLocalDate()))
            else -> "${words.relative(next.toLocalDate(), now.toLocalDate())}, ${words.time(next)}".capital()
        },
    )
    if (minutes != null) FactRow(stringResource(R.string.fact_length), words.duration(minutes))
    one.remindersBefore?.let { FactRow(stringResource(R.string.fact_reminders), reminders(it)) }
}

/** The result of yesterday, and the dates ahead that differ from the rule: left out, or at another time. */
private fun LazyListScope.nearDates(one: Schedule, agenda: Agenda, today: LocalDate, model: ScheduleModel) {
    val own = agenda.appointments.filter { it.scheduleId == one.id }.groupBy { it.starts.inIndia().toLocalDate() < today }
    own[true]?.lastOrNull()?.let { item("yesterday") { FactRow(stringResource(R.string.fact_yesterday), result(it)) } }
    one.changed?.let { dates ->
        if (dates.isNotEmpty()) item("changed") { SectionTitle(stringResource(R.string.changed_dates)) }
        items(dates) { ChangedDateLine(model, one, it, today) }
        return
    }
    val changed = own[false].orEmpty().filter { it.cancelled || one.time != null && it.starts.inIndia().toLocalTime() != one.time }
    if (changed.isEmpty()) return
    item("changed") { SectionTitle(stringResource(R.string.changed_dates)) }
    items(changed, Appointment::id) {
        val words = words()
        val at = it.starts.inIndia()
        TitleAndLines(
            words.shortDate(at.toLocalDate(), today),
            listOf(if (it.cancelled) stringResource(R.string.skipped_date) else stringResource(R.string.time_instead, words.time(at), words.time(one.time!!))),
            Modifier.fillMaxWidth().padding(16.dp, 8.dp).semantics(mergeDescendants = true) {},
        )
    }
}

@Composable
private fun result(one: Appointment): String {
    val states = one.reminders.map { it.state }
    val reminders = when {
        one.cancelled -> stringResource(R.string.skipped_date)
        states.isEmpty() -> stringResource(R.string.no_reminder)
        states.size == 1 -> stringResource(states[0].word)
        states.all { it == ReminderState.Sent } -> stringResource(if (states.size == 2) R.string.both_sent else R.string.all_sent)
        else -> one.reminders.map { "${before(it.minutesBefore)}: ${stringResource(it.state.word)}" }.joinToString(", ")
    }
    return listOfNotNull(if (one.done) stringResource(R.string.topic_done) else null, reminders).joinToString(" · ").capital()
}

private val ReminderState.word get() = when (this) {
    ReminderState.Planned -> R.string.state_planned
    ReminderState.Sent -> R.string.state_sent
    ReminderState.Unconfirmed -> R.string.state_unconfirmed
    ReminderState.Failed -> R.string.state_failed
    ReminderState.Missed -> R.string.state_missed
    ReminderState.Cancelled -> R.string.state_cancelled
    ReminderState.Unsettled -> R.string.state_unsettled
    ReminderState.Other -> R.string.state_other
}

/**
 * The part that this schedule belongs to. A bill is known by the id of its date. A routine and a goal are known only by their name:
 * the API does not say which schedules they count.
 */
@Composable
private fun PartOf(one: Schedule, today: Today, agenda: Agenda?, nav: Navigator, hide: Boolean) {
    val words = words()
    val ids = agenda?.appointments.orEmpty().filter { it.scheduleId == one.id }.map { it.id }.toSet()
    val open = today.bills.open.find { it.occurrenceId in ids }
    val coming = today.bills.coming.find { it.occurrenceId in ids }
    val routine = today.routines.items.find { it.name.equals(one.title, ignoreCase = true) }
    val topic = today.learning.next.find { one.title == it.goal || one.title == "Study: ${it.goal}" }
    val (part, line) = when {
        open != null -> Part.Bills to stringResource(R.string.bill_open, open.name, words.shortDay(open.due.inIndia().toLocalDate()))
        coming != null -> Part.Bills to stringResource(R.string.bill_due, coming.name, words.shortDay(coming.due.inIndia().toLocalDate()))
        routine != null -> Part.Routines to stringResource(
            if (today.routines.weekStart == today.date.monday()) R.string.days_this_week else R.string.days_last_week,
            routine.name, routine.markedDays, routine.goalDays,
        )
        topic != null -> Part.Learning to stringResource(R.string.next_topic_is, topic.topic).capital()
        else -> return
    }
    Spacer(Modifier.height(12.dp))
    PartRow(part, listOf(line.hidingAmounts(hide)), { nav.open(part.route) })
}
