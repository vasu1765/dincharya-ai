package app.dincharya.ui.routines

import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import app.dincharya.R
import app.dincharya.data.AppData
import app.dincharya.data.Problem
import app.dincharya.data.Repository
import app.dincharya.data.Routine
import app.dincharya.data.RoutineCount
import app.dincharya.ui.Navigator
import app.dincharya.ui.Routes
import app.dincharya.ui.areas.Gone
import app.dincharya.ui.areas.Scrolling
import app.dincharya.ui.areas.weekTitle
import app.dincharya.ui.components.DayMark
import app.dincharya.ui.components.EmptyText
import app.dincharya.ui.components.FactRow
import app.dincharya.ui.components.MarksKey
import app.dincharya.ui.components.Part
import app.dincharya.ui.components.PartOff
import app.dincharya.ui.components.PartTopBar
import app.dincharya.ui.components.RoutineBlock
import app.dincharya.ui.components.RowDivider
import app.dincharya.ui.components.Screen
import app.dincharya.ui.components.ScreenState
import app.dincharya.ui.components.SectionTitle
import app.dincharya.ui.components.TelegramHint
import app.dincharya.ui.components.rememberNow
import app.dincharya.ui.components.words
import app.dincharya.ui.inIndia
import app.dincharya.ui.loaded
import app.dincharya.ui.screenState
import java.time.LocalDate
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.combine

/** This week in days with your own steps, and last week in one line for each routine. */
@Composable
fun RoutinesScreen(data: AppData, nav: Navigator) {
    val answer by loaded(data) { data.repository.routines() }
    val today = rememberNow(data.clock).toLocalDate()
    val ids = answer.data?.weeks?.firstOrNull()?.items.orEmpty().map { it.id }
    val steps by remember(data, ids) { data.repository.stepsOf(ids) }.collectAsStateWithLifecycle(emptyMap())
    Screen(
        { PartTopBar(stringResource(R.string.routines), part = Part.Routines, off = answer.data?.enabled == false, onBack = nav::back) },
        answer.screenState(), today, data.repository::refresh, { nav.open(Routes.CONNECTION) },
    ) { routines ->
        // a day after the answer is not called "not marked": only Telegram knows it
        val known = answer.asOf?.inIndia()?.toLocalDate() ?: today
        Scrolling {
            if (!routines.enabled) PartOff(Part.Routines)
            else if (routines.weeks.all { it.items.isEmpty() }) EmptyText(stringResource(R.string.areas_no_routines), example = "Track yoga, 5 times a week")
            else routines.weeks.forEachIndexed { index, week ->
                if (week.items.isNotEmpty()) SectionTitle(weekTitle(week.weekStart, today))
                if (index == 0) {
                    week.items.forEachIndexed { place, routine ->
                        if (place > 0) RowDivider()
                        Week(routine, known, steps[routine.id].orEmpty()) { nav.open(Routes.routine(routine.id)) }
                    }
                    if (week.items.isNotEmpty()) MarksKey()
                } else for (routine in week.items) FactRow(routine.name, routine.inWords())
            }
        }
    }
}

/** One routine: both weeks with their days. */
@Composable
fun RoutineScreen(data: AppData, nav: Navigator, id: String) {
    val answer by loaded(data, id) { data.repository.routine(id) }
    val today = rememberNow(data.clock).toLocalDate()
    val state: ScreenState<Routine?> = if (answer.problem == Problem.NotFound) ScreenState.Ready(null) else answer.screenState()
    Screen(
        { PartTopBar(stringResource(R.string.routines), part = Part.Routines, off = answer.data?.enabled == false, onBack = nav::back) },
        state, today, data.repository::refresh, { nav.open(Routes.CONNECTION) },
    ) { shown ->
        val weeks = shown?.weeks.orEmpty().mapNotNull { week -> week.items.firstOrNull()?.let { week.weekStart to it } }
        val known = answer.asOf?.inIndia()?.toLocalDate() ?: today
        if (shown?.enabled == false) Scrolling { PartOff(Part.Routines) }
        else if (shown == null || weeks.isEmpty()) Gone(stringResource(R.string.routines_gone), stringResource(R.string.routines_all), nav::back)
        else Scrolling {
            weeks.forEachIndexed { index, (monday, routine) ->
                SectionTitle(weekTitle(monday, today))
                Week(routine, known, if (index == 0) shown.steps else emptyList())
            }
            MarksKey()
            TelegramHint(stringResource(R.string.routines_hint), command = "Did ${weeks.first().second.name} 40 minutes")
        }
    }
}

@Composable
private fun Week(routine: RoutineCount, known: LocalDate, steps: List<String>, onClick: (() -> Unit)? = null) = RoutineBlock(
    routine.name, routine.goalDays, routine.markedDays,
    routine.days.map { it.date to DayMark.of(it.date, it.planned, it.marked, known) }, routine.minutes, steps = steps, onClick = onClick,
)

/** 5 of 5 days · 3 h 20 min */
@Composable
private fun RoutineCount.inWords(): String {
    if (markedDays == 0) return stringResource(R.string.areas_nothing_recorded)
    val days = pluralStringResource(R.plurals.routines_days, goalDays, markedDays, goalDays)
    return if (minutes == 0) days else "$days · ${words().duration(minutes)}"
}

/** The steps are only in the answer of each routine. */
private fun Repository.stepsOf(ids: List<String>): Flow<Map<String, List<String>>> = combine(ids.map { routine(it) }) { answers ->
    answers.mapNotNull { it.data }.mapNotNull { one -> one.weeks.flatMap { it.items }.firstOrNull()?.let { it.id to one.steps } }.toMap()
}
