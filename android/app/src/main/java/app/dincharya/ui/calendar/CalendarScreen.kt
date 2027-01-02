package app.dincharya.ui.calendar

import androidx.compose.foundation.gestures.detectHorizontalDragGestures
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyListScope
import androidx.compose.foundation.lazy.items
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringArrayResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import app.dincharya.R
import app.dincharya.core.monday
import app.dincharya.data.Agenda
import app.dincharya.data.AppData
import app.dincharya.data.Festival
import app.dincharya.data.Loaded
import app.dincharya.data.LunarConvention
import app.dincharya.data.LunarMonth
import app.dincharya.data.LunarMonths
import app.dincharya.data.PanchangDay
import app.dincharya.data.PanchangMonth
import app.dincharya.data.Problem
import app.dincharya.data.SunDay
import app.dincharya.ui.CalendarView
import app.dincharya.ui.Navigator
import app.dincharya.ui.Routes
import app.dincharya.ui.areas.hidesAmounts
import app.dincharya.ui.change.ADD_END
import app.dincharya.ui.change.AddButton
import app.dincharya.ui.components.AllSchedulesRow
import app.dincharya.ui.components.Arrows
import app.dincharya.ui.components.DataStatus
import app.dincharya.ui.components.DateHeader
import app.dincharya.ui.components.EventRow
import app.dincharya.ui.components.LoadingLines
import app.dincharya.ui.components.LunarDateRow
import app.dincharya.ui.components.MonthDate
import app.dincharya.ui.components.MonthGrid
import app.dincharya.ui.components.PanchangMissing
import app.dincharya.ui.components.Screen
import app.dincharya.ui.components.ScreenState
import app.dincharya.ui.components.SectionTitle
import app.dincharya.ui.components.Signs
import app.dincharya.ui.components.TithiRow
import app.dincharya.ui.components.TitleAndLines
import app.dincharya.ui.components.ViewSwitch
import app.dincharya.ui.components.WeekDayRow
import app.dincharya.ui.components.calendarViews
import app.dincharya.ui.components.dayList
import app.dincharya.ui.components.rememberNow
import app.dincharya.ui.components.words
import app.dincharya.ui.inIndia
import app.dincharya.ui.loaded
import app.dincharya.ui.needsToken
import java.time.LocalDate
import java.time.LocalDateTime
import java.time.YearMonth
import kotlinx.coroutines.flow.flowOf

private val FIRST_KEPT = LocalDate.of(2020, 1, 1)              // the limits of API section 3
private val FIRST_SKY = LocalDate.of(1901, 1, 1)
private val LAST_SKY = LocalDate.of(2100, 12, 31)

/** Any date, with its appointments and its lunar day. Without a [date]: today. In the month it is any day of it. */
@Composable
fun CalendarScreen(data: AppData, nav: Navigator, view: CalendarView, date: LocalDate?) {
    val now = rememberNow(data.clock)
    val shown = date ?: now.toLocalDate()
    when (view) {
        CalendarView.Day -> DayScreen(data, nav, shown, now)
        CalendarView.Week -> WeekScreen(data, nav, shown, now)
        CalendarView.Month -> MonthScreen(data, nav, YearMonth.from(shown), now)
    }
}

// -- the frame of the three views -------------------------------------------------------------------------------------

/** The days from [first] to [last]. Appointments and sky come separately, and one without the other is still a calendar. */
@Composable
private fun Frame(
    data: AppData, nav: Navigator, view: CalendarView, first: LocalDate, last: LocalDate, now: LocalDateTime, title: String, subtitle: String?,
    agenda: Loaded<Agenda>, skies: List<Loaded<*>>, content: LazyListScope.() -> Unit,
) {
    val today = now.toLocalDate()
    fun go(date: LocalDate) = nav.replace(Routes.calendar(view, date))
    fun step(by: Long) = when (view) {
        CalendarView.Day -> first.plusDays(by)
        CalendarView.Week -> first.plusWeeks(by)
        CalendarView.Month -> first.plusMonths(by)
    }
    val before = if (first > FIRST_SKY) ({ go(step(-1)) }) else null
    val after = if (last < LAST_SKY) ({ go(step(1)) }) else null
    val (beforeWord, afterWord) = when (view) {
        CalendarView.Day -> R.string.day_before to R.string.day_after
        CalendarView.Week -> R.string.week_before to R.string.week_after
        CalendarView.Month -> R.string.month_before to R.string.month_after
    }
    Screen(
        header = {
            DateHeader(title, subtitle = subtitle, onTitle = { go(today) }) { Arrows(stringResource(beforeWord), before, stringResource(afterWord), after) }
        },
        state = frameState(agenda, skies),
        today = today, onRefresh = data.repository::refresh, onConnect = { nav.open(Routes.CONNECTION) },
        modifier = Modifier.pointerInput(first, view) {
            var moved = 0f
            detectHorizontalDragGestures({ moved = 0f }, {
                if (moved > 64.dp.toPx()) before?.invoke() else if (moved < -64.dp.toPx()) after?.invoke()
            }) { _, by -> moved += by }
        },
        add = { AddButton { nav.open(Routes.newSchedule(first.takeIf { view == CalendarView.Day && it >= today })) } },
    ) {
        LazyColumn(Modifier.fillMaxSize(), contentPadding = ADD_END) {
            item("views") {
                ViewSwitch(calendarViews(), view.ordinal, {
                    nav.replace(Routes.calendar(CalendarView.entries[it], if (today in first..last) today else first))
                })
                AllSchedulesRow({ nav.open(Routes.SCHEDULES) })
            }
            when {
                agenda.data != null || skies.any { it.data != null } -> content()
                agenda.loading || skies.any { it.loading } -> item("loading") { LoadingLines() }
                agenda.problem == Problem.NotReachable -> notHere(R.string.not_saved, data.repository::refresh)
                // otherwise the line above already says that the answer could not be read
            }
        }
    }
}

/** The switch and "All schedules" stay in every state, so only a missing token takes the whole screen. */
private fun frameState(agenda: Loaded<Agenda>, skies: List<Loaded<*>>): ScreenState<Unit> {
    val all = skies + agenda
    if (all.any { it.problem.needsToken }) return ScreenState.NoToken
    val away = all.any { it.problem == Problem.NotReachable }
    return ScreenState.Ready(Unit, DataStatus(
        loading = all.any { it.loading && it.data != null },
        offlineAsOf = if (away) all.mapNotNull { it.asOf }.minOrNull()?.inIndia() else null,
        unreadable = agenda.problem != null && agenda.problem != Problem.NotReachable,
    ))
}

/** Before 2020 there is nothing to ask for. */
@Composable
private fun agendaOf(data: AppData, first: LocalDate, last: LocalDate) = loaded(data, first, last) {
    if (last < FIRST_KEPT) flowOf(Loaded(Agenda(first, last, emptyList(), false, last)))
    else data.repository.agenda(maxOf(first, FIRST_KEPT), last)
}

/** In place of appointments: still loading, or not on this phone. */
private fun LazyListScope.withoutAgenda(agenda: Loaded<Agenda>, onRetry: () -> Unit) {
    if (agenda.loading) item("loading") { LoadingLines() }
    else if (agenda.problem == Problem.NotReachable) notHere(R.string.appointments_not_saved, onRetry)
}

private fun LazyListScope.more(agenda: Agenda) { if (agenda.more) item("more") { Sentence(stringResource(R.string.more_appointments)) } }

private fun Navigator.schedule(agenda: Agenda, id: String) { agenda.appointments.find { it.id == id }?.let { open(Routes.schedule(it.scheduleId, it.starts)) } }

// -- day --------------------------------------------------------------------------------------------------------------

@Composable
private fun DayScreen(data: AppData, nav: Navigator, date: LocalDate, now: LocalDateTime) {
    val words = words()
    val today = now.toLocalDate()
    val agenda by agendaOf(data, date, date)
    val sky by loaded(data, date) { data.repository.panchangDay(date) }
    val settings by loaded(data) { data.repository.settings() }
    val topics = if (date == today) loaded(data) { data.repository.today() }.value.data?.learning?.next else null
    val events = agenda.data?.appointments?.events(topics.orEmpty(), hidesAmounts(data))
    val subtitle = listOfNotNull(
        words.weekday(date), if (date == today) stringResource(R.string.day_today) else null, if (date.year != today.year) "${date.year}" else null,
    ).joinToString(", ") + agenda.data.count(date)
    Frame(data, nav, CalendarView.Day, date, date, now, words.day(date), subtitle, agenda, listOf(sky)) {
        item("sky") {
            val known = sky.data
            if (known != null) DaySky(known, settings.data?.lunarConvention) else if (!sky.loading) PanchangMissing()
        }
        items(sky.data?.festivals.orEmpty(), { "festival ${it.name} ${it.tradition}" }) { FestivalRow(it) }
        val list = agenda.data
        if (list == null) withoutAgenda(agenda, data.repository::refresh)
        else if (list.appointments.isEmpty()) item("none") {
            Sentence(when {
                date < FIRST_KEPT -> stringResource(R.string.none_before_2020)
                date > list.plannedUntil -> stringResource(R.string.not_planned_yet, words.longDay(list.plannedUntil))
                else -> stringResource(R.string.no_appointments)
            })
        }
        dayList(date, events.orEmpty(), sky.data?.run { sun(sunrise, sunset) }, now, { nav.schedule(list!!, it.id) })
        if (list != null) more(list)
    }
}

/** " · 5 appointments": the exact number, for the day whose three dots mean three or more. */
@Composable
private fun Agenda?.count(date: LocalDate): String {
    val planned = this?.appointments?.count { !it.cancelled && it.starts.inIndia().toLocalDate() == date } ?: 0
    return if (planned == 0 || this!!.more) "" else " · " + pluralStringResource(R.plurals.appointments, planned, planned)
}

@Composable
private fun DaySky(sky: PanchangDay, convention: LunarConvention?) {
    val words = words()
    val lines = sky.changes.orEmpty().after(sky.sunrise).map { stringResource(R.string.tithi_begins, words.tithi(it.ordinal), words.time(it.at.inIndia())) }
    val month = sky.month?.let { monthName(it, convention) }
    val place = if (sky.place == "New Delhi") stringResource(R.string.new_delhi) else sky.place
    TithiRow(sky.tithiAtSunrise?.ordinal, lines + listOfNotNull(month, place, stringResource(R.string.indian_time)).joinToString(" · "), moon = 48.dp)
}

/** In the saved convention. Nothing chosen: in both, because they differ for half of each month. */
@Composable
private fun monthName(months: LunarMonths, convention: LunarConvention?): String {
    val purnimanta = lunarMonth(months.purnimanta)?.let { "$it (${stringResource(R.string.purnimanta)})" }
    val amanta = lunarMonth(months.amanta)?.let { "$it (${stringResource(R.string.amanta)})" }
    val named = when (convention) {
        LunarConvention.Purnimanta -> purnimanta
        LunarConvention.Amanta -> amanta
        else -> listOfNotNull(purnimanta, amanta).joinToString(", ").ifEmpty { null }
    }
    return named ?: stringResource(R.string.lunar_month_unsure)
}

private val MONTHS = listOf("Chaitr", "Vaishakh", "Jyeshth", "Ashadh", "Shravan", "Bhadrapad", "Ash", "Kartik", "Margashir", "Paush", "Magh", "Phalgun")

@Composable
private fun lunarMonth(month: LunarMonth?): String? {
    if (month == null) return null
    val number = MONTHS.indexOfFirst { month.name.startsWith(it) }
    val name = if (number < 0) month.name else stringArrayResource(R.array.lunar_months)[number]
    return if (month.adhika) stringResource(R.string.adhika_month, name) else name
}

/** A checked date, with its tradition and its source. */
@Composable
private fun FestivalRow(festival: Festival) = TitleAndLines(
    festival.name, listOf("${tradition(festival)} · ${festival.source}"),
    Modifier.padding(start = 16.dp, end = 16.dp, bottom = 12.dp).semantics(mergeDescendants = true) {},
)

@Composable
private fun tradition(festival: Festival) = if (festival.tradition == "Delhi") stringResource(R.string.delhi) else festival.tradition

// -- week -------------------------------------------------------------------------------------------------------------

@Composable
private fun WeekScreen(data: AppData, nav: Navigator, date: LocalDate, now: LocalDateTime) {
    val words = words()
    val today = now.toLocalDate()
    val first = date.monday()
    val last = first.plusDays(6)
    val agenda by agendaOf(data, first, last)
    val skies = setOf(YearMonth.from(first), YearMonth.from(last)).map { month -> loaded(data, month) { data.repository.panchangMonth(month) }.value }
    val moons = skies.flatMap { it.data?.days.orEmpty() }.associate { it.date to it.tithiAtSunrise?.ordinal }
    // what began before Monday and still runs stands on Monday
    val entries = agenda.data?.appointments?.events(hideAmounts = hidesAmounts(data))?.groupBy { maxOf(it.start.toLocalDate(), first) }
    val title = if (first.month == last.month) "${first.dayOfMonth}–${words.day(last)}" else "${words.shortDay(first)} – ${words.shortDay(last)}"
    val subtitle = listOfNotNull("${last.year}", if (today in first..last) stringResource(R.string.this_week) else null).joinToString(", ")
    Frame(data, nav, CalendarView.Week, first, last, now, title, subtitle, agenda, skies) {
        if (skies.any { it.data == null && !it.loading }) item("no sky") { PanchangMissing() }
        val list = agenda.data
        if (list == null) withoutAgenda(agenda, data.repository::refresh)
        else if (list.appointments.isEmpty() && last < FIRST_KEPT) item("none") { Sentence(stringResource(R.string.none_before_2020)) }
        for (i in 0L..6L) {
            val day = first.plusDays(i)
            val events = entries?.get(day).orEmpty()
            val planned = list != null && day in FIRST_KEPT..list.plannedUntil
            item("day $day") { WeekDayRow(day, moons[day], today, planned && events.isEmpty(), { nav.open(Routes.day(day)) }) }
            if (list != null && day > list.plannedUntil && events.isEmpty()) item("unplanned $day") {
                Sentence(stringResource(R.string.not_planned_yet, words.longDay(list.plannedUntil)))
            }
            items(events, { "event ${it.id}" }) { EventRow(it, { nav.schedule(list!!, it.id) }, over = it.isOver(now), day = day) }
        }
        if (list != null) more(list)
    }
}

// -- month ------------------------------------------------------------------------------------------------------------

@Composable
private fun MonthScreen(data: AppData, nav: Navigator, month: YearMonth, now: LocalDateTime) {
    val words = words()
    val first = month.atDay(1)
    val last = month.atEndOfMonth()
    val agenda by agendaOf(data, first, last)
    val sky by loaded(data, month) { data.repository.panchangMonth(month) }
    val noTable = sky.data?.festivals?.isEmpty() == true &&
        loaded(data, month.year) { data.repository.festivals(month.year) }.value.data?.festivals?.isEmpty() == true
    val counts = agenda.data?.appointments.orEmpty().filter { !it.cancelled }.groupingBy { it.starts.inIndia().toLocalDate() }.eachCount()
    val moons = sky.data?.days.orEmpty().associate { it.date to it.tithiAtSunrise?.ordinal }
    val festivals = sky.data?.festivals.orEmpty().groupBy({ it.date }, { it.name })
    // none is said only of a day whose appointments were read and are planned
    val read = agenda.data?.let { list -> FIRST_KEPT..minOf(list.plannedUntil, if (list.more) counts.keys.maxOrNull()?.minusDays(1) ?: first.minusDays(1) else last) }
    val days = (1..month.lengthOfMonth()).map(month::atDay).associateWith { day ->
        MonthDate(day, moons[day], if (read != null && day in read) counts[day] ?: 0 else counts[day], festivals[day]?.joinToString(", "))
    }
    fun open(day: LocalDate) { nav.open(Routes.day(day)) }
    Frame(data, nav, CalendarView.Month, first, last, now, words.month(month), null, agenda, listOf(sky)) {
        item("grid") { MonthGrid(month, days, now.toLocalDate(), ::open) }
        item("signs") { Signs() }
        val list = agenda.data
        if (list != null) more(list) else withoutAgenda(agenda, data.repository::refresh)
        val moonsOf = sky.data
        if (moonsOf == null) { if (!sky.loading) item("no sky") { PanchangMissing(Modifier.padding(top = 12.dp)) } }
        else {
            item("lunar title") { SectionTitle(stringResource(R.string.lunar_dates)) }
            items(lunarDates(moonsOf)) { row ->
                LunarDateRow(
                    row.dates, row.tithi, festival = row.festival != null, onClick = { open(row.dates.first()) },
                    title = row.festival?.name ?: row.tithi?.let(words::tithi) ?: stringResource(R.string.tithi_unsure),
                    note = when {
                        row.festival != null -> stringResource(R.string.checked_for, tradition(row.festival))
                        row.tithi == null -> stringResource(R.string.tithi_too_close)
                        row.dates.size > 1 -> stringResource(R.string.two_sunrises)
                        else -> null
                    },
                )
            }
            if (noTable) item("no table") { Sentence(stringResource(R.string.no_festival_dates, month.year)) }
        }
    }
}

internal data class LunarDate(val dates: List<LocalDate>, val tithi: Int?, val festival: Festival? = null)

/** Ekadashi, Purnima, Amavasya, the festivals of the table, and each day whose Tithi is uncertain. Nothing is calculated here. */
internal fun lunarDates(month: PanchangMonth): List<LunarDate> {
    val named = mutableListOf<LunarDate>()
    for (day in month.days.sortedBy(SunDay::date)) {
        val tithi = day.tithiAtSunrise?.ordinal
        val before = named.lastOrNull()
        if (tithi == null) named += LunarDate(listOf(day.date), null)
        else if (tithi in setOf(11, 15, 26, 30)) {
            if (before?.tithi == tithi && before.dates.last().plusDays(1) == day.date) named[named.lastIndex] = before.copy(dates = before.dates + day.date)
            else named += LunarDate(listOf(day.date), tithi)
        }
    }
    val festivals = month.festivals.map { one -> LunarDate(listOf(one.date), month.days.find { it.date == one.date }?.tithiAtSunrise?.ordinal, one) }
    return (named + festivals).sortedBy { it.dates.first() }
}
