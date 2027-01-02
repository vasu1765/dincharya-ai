package app.dincharya.ui

import androidx.annotation.StringRes
import androidx.compose.foundation.layout.Box
import androidx.compose.runtime.Composable
import androidx.compose.ui.res.stringResource
import app.dincharya.R
import app.dincharya.data.AppData
import app.dincharya.ui.areas.AreasScreen
import app.dincharya.ui.assistant.AssistantScreen
import app.dincharya.ui.bills.BillsScreen
import app.dincharya.ui.calendar.CalendarScreen
import app.dincharya.ui.calendar.ScheduleScreen
import app.dincharya.ui.calendar.SchedulesScreen
import app.dincharya.ui.change.FormScreen
import app.dincharya.ui.change.RemindersScreen
import app.dincharya.ui.change.SettingScreen
import app.dincharya.ui.components.PartTopBar
import app.dincharya.ui.dashboard.TodayScreen
import app.dincharya.ui.learning.GoalScreen
import app.dincharya.ui.learning.LearningScreen
import app.dincharya.ui.reflection.ReflectionScreen
import app.dincharya.ui.routines.RoutineScreen
import app.dincharya.ui.routines.RoutinesScreen
import app.dincharya.ui.settings.ConnectionScreen
import app.dincharya.ui.settings.SettingsScreen
import app.dincharya.ui.settings.StatusScreen
import java.time.LocalDate
import java.time.OffsetDateTime

/** One place for each screen. The default shows only the title; the app uses [of]. */
class Screens(
    // A4: ui/dashboard, ui/calendar
    val today: @Composable (Navigator) -> Unit = { Waiting(R.string.today) },
    /** The date is null when the calendar opens from the bar: today. In a month view it is the first of the month. */
    val calendar: @Composable (Navigator, CalendarView, LocalDate?) -> Unit = { _, _, _ -> Waiting(R.string.calendar) },
    val schedules: @Composable (Navigator) -> Unit = { Waiting(R.string.schedules, it) },
    val schedule: @Composable (Navigator, String, OffsetDateTime?) -> Unit = { nav, _, _ -> Waiting(R.string.schedules, nav) },
    /** A new schedule, perhaps with its date, or the change of the one with this id. */
    val form: @Composable (Navigator, String?, LocalDate?) -> Unit = { nav, _, _ -> Waiting(R.string.new_schedule, nav) },
    /** The text, if there is one, goes into the field and is not sent. */
    val assistant: @Composable (Navigator, String?) -> Unit = { _, _ -> Waiting(R.string.assistant) },
    // A5: the parts and the status
    val areas: @Composable (Navigator) -> Unit = { Waiting(R.string.areas) },
    val learning: @Composable (Navigator) -> Unit = { Waiting(R.string.learning, it) },
    val goal: @Composable (Navigator, String) -> Unit = { nav, _ -> Waiting(R.string.learning, nav) },
    val routines: @Composable (Navigator) -> Unit = { Waiting(R.string.routines, it) },
    val routine: @Composable (Navigator, String) -> Unit = { nav, _ -> Waiting(R.string.routines, nav) },
    val bills: @Composable (Navigator) -> Unit = { Waiting(R.string.bills, it) },
    val reflection: @Composable (Navigator) -> Unit = { Waiting(R.string.reflection, it) },
    val settings: @Composable (Navigator) -> Unit = { Waiting(R.string.settings) },
    val connection: @Composable (Navigator) -> Unit = { Waiting(R.string.settings, it) },
    val status: @Composable (Navigator) -> Unit = { Waiting(R.string.settings, it) },
    val reminders: @Composable (Navigator) -> Unit = { Waiting(R.string.reminders_title, it) },
    val setting: @Composable (Navigator, String) -> Unit = { nav, _ -> Waiting(R.string.settings, nav) },
) {
    companion object {
        /** The real screens, one line for each: `goal = { nav, id -> GoalScreen(data, nav, id) },`. */
        fun of(data: AppData) = Screens(
            // A4
            today = { TodayScreen(data, it) },
            calendar = { nav, view, date -> CalendarScreen(data, nav, view, date) },
            schedules = { SchedulesScreen(data, it) },
            schedule = { nav, id, starts -> ScheduleScreen(data, nav, id, starts) },
            form = { nav, id, date -> FormScreen(data, nav, id, date) },
            assistant = { nav, text -> AssistantScreen(data, nav, text) },
            // A5
            areas = { AreasScreen(data, it) },
            learning = { LearningScreen(data, it) },
            goal = { nav, id -> GoalScreen(data, nav, id) },
            routines = { RoutinesScreen(data, it) },
            routine = { nav, id -> RoutineScreen(data, nav, id) },
            bills = { BillsScreen(data, it) },
            reflection = { ReflectionScreen(data, it) },
            settings = { SettingsScreen(data, it) },
            connection = { ConnectionScreen(data, it) },
            status = { StatusScreen(data, it) },
            reminders = { RemindersScreen(data, it) },
            setting = { nav, name -> SettingScreen(data, nav, name) },
        )
    }
}

/** Only the title, until the screen exists. */
@Composable
private fun Waiting(@StringRes title: Int, nav: Navigator? = null) =
    Box { PartTopBar(stringResource(title), onBack = nav?.let { { it.back() } }) }
