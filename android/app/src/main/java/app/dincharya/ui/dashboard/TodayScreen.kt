package app.dincharya.ui.dashboard

import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import app.dincharya.R
import app.dincharya.data.AppData
import app.dincharya.data.Health
import app.dincharya.data.Loaded
import app.dincharya.data.Sky
import app.dincharya.data.Today
import app.dincharya.ui.Navigator
import app.dincharya.ui.Routes
import app.dincharya.ui.areas.facts
import app.dincharya.ui.calendar.Sentence
import app.dincharya.ui.calendar.after
import app.dincharya.ui.calendar.events
import app.dincharya.ui.calendar.sun
import app.dincharya.ui.components.ConnectionButton
import app.dincharya.ui.components.DateHeader
import app.dincharya.ui.components.DayEvent
import app.dincharya.ui.components.LinkRow
import app.dincharya.ui.components.NextRow
import app.dincharya.ui.components.NoticeLine
import app.dincharya.ui.components.PanchangMissing
import app.dincharya.ui.components.Part
import app.dincharya.ui.components.PartRow
import app.dincharya.ui.components.RowDivider
import app.dincharya.ui.components.Screen
import app.dincharya.ui.components.TithiRow
import app.dincharya.ui.components.dayList
import app.dincharya.ui.components.nextEvent
import app.dincharya.ui.components.rememberNow
import app.dincharya.ui.components.words
import app.dincharya.ui.inIndia
import app.dincharya.ui.loaded
import app.dincharya.ui.screenState
import java.time.LocalDate
import java.time.LocalDateTime

/** What comes next today, and what needs attention, in one look. */
@Composable
fun TodayScreen(data: AppData, nav: Navigator) {
    val now = rememberNow(data.clock)
    val answer by loaded(data) { data.repository.today() }
    val health by loaded(data) { data.repository.health() }
    val date = answer.data?.date ?: now.toLocalDate()                    // the list and its title change together at midnight
    var earlier by rememberSaveable(date.toEpochDay()) { mutableStateOf(false) }
    val words = words()
    Screen(
        header = {
            DateHeader(words.day(date), subtitle = words.weekday(date)) {
                ConnectionButton(answer.problem == null, answer.asOf?.inIndia(), date) { nav.open(Routes.SETTINGS) }
            }
        },
        state = answer.screenState(), today = date, onRefresh = data.repository::refresh, onConnect = { nav.open(Routes.CONNECTION) },
    ) { today ->
        val events = today.appointments?.events(today.learning.next)
        val settled = today.appointments.orEmpty().filter { it.cancelled || it.done }.map { it.id }
        fun open(event: DayEvent) { today.appointments?.find { it.id == event.id }?.let { nav.open(Routes.schedule(it.scheduleId)) } }
        val next = nextEvent(events.orEmpty().filter { it.id !in settled }, now)
        val notices = notices(health, now)
        val overdue = overdue(today, date, answer)
        val parts = Part.entries.map { it to today.facts(it, date) }.filter { it.second.isNotEmpty() }
        LazyColumn(Modifier.fillMaxSize()) {
            if (next != null) item("next") { NextRow(next, now, { open(next) }, Modifier.padding(bottom = 8.dp)) }
            if (overdue != null) item("overdue") { NoticeLine(overdue, { nav.open(Part.Bills.route) }) }
            items(notices) { NoticeLine(it, { nav.open(Routes.STATUS) }) }
            item("sky") { today.panchang?.let { TodaySky(it) } ?: PanchangMissing() }
            if (events.isNullOrEmpty()) item("none") {
                Sentence(stringResource(if (events == null) R.string.no_list_today else R.string.no_appointments_today))
            }
            dayList(
                date, events.orEmpty(), today.panchang?.run { sun(sunrise, sunset) }, now,
                ::open,
                earlierOpen = earlier, onEarlier = { earlier = !earlier },
            )
            if (today.more) item("more") { LinkRow(stringResource(R.string.all_of_today), { nav.open(Routes.day(date)) }, Modifier.fillMaxWidth()) }
            item("gap") { Spacer(Modifier.height(8.dp)) }
            items(parts, { it.first }) { (part, lines) ->
                if (part != parts.first().first) RowDivider()
                PartRow(part, lines, { nav.open(part.route) })
            }
        }
    }
}

@Composable
private fun TodaySky(sky: Sky) {
    val words = words()
    TithiRow(
        sky.tithiAtSunrise?.ordinal,
        sky.changes.orEmpty().after(sky.sunrise).map { stringResource(R.string.tithi_from, words.tithi(it.ordinal), words.time(it.at.inIndia())) },
    )
}

/** Bills whose date has passed, in one line. Out of saved data it says of when it is. */
@Composable
private fun overdue(today: Today, date: LocalDate, answer: Loaded<Today>): String? {
    val late = today.bills.open.filter { it.due.inIndia().toLocalDate() < date }.sortedBy { it.due }.distinctBy { it.billId }
    if (!today.bills.enabled || late.isEmpty()) return null
    val text = if (late.size > 1) pluralStringResource(R.plurals.bills_overdue, late.size, late.size)
    else stringResource(R.string.areas_open_since, late[0].name, words().shortDay(late[0].due.inIndia().toLocalDate()))
    return text + asOf(answer, date)
}

/** " · as of 8:10 AM" behind what the phone's clock cannot know. */
@Composable
private fun asOf(answer: Loaded<*>, today: LocalDate) =
    answer.asOf?.takeIf { answer.problem != null }?.let { " · " + stringResource(R.string.as_of, words().moment(it.inIndia(), today)) }.orEmpty()

private const val WARNING_DAYS = 5L

/** What needs attention, only if there is something. Each line opens the status. */
@Composable
private fun notices(health: Loaded<Health>, now: LocalDateTime): List<String> {
    val state = health.data ?: return if (health.loading) emptyList() else listOf(stringResource(R.string.reminders_not_read))
    val asOf = asOf(health, now.toLocalDate())
    val unsure = state.reminders?.unconfirmed ?: 0
    val held = state.reminders?.datesOnHold ?: 0
    val ends = state.approvalEnds?.inIndia()
    return listOfNotNull(
        if (health.problem == null && state.bot?.run { receiving && sending } == false) stringResource(R.string.reminders_stopped) else null,
        if (state.reminders == null) stringResource(R.string.reminders_not_read) + asOf else null,
        if (unsure > 0) pluralStringResource(R.plurals.reminders_unsure, unsure, unsure) + asOf else null,
        if (held > 0) pluralStringResource(R.plurals.dates_on_hold, held, held) + asOf else null,
        if (ends == null || ends > now.plusDays(WARNING_DAYS)) null
        else stringResource(if (ends > now) R.string.approval_ends else R.string.approval_ended, words().shortDay(ends.toLocalDate())) + asOf,
    )
}
