package app.dincharya.ui

import androidx.annotation.StringRes
import androidx.compose.foundation.layout.Box
import androidx.compose.runtime.Composable
import androidx.compose.ui.res.stringResource
import app.dincharya.R
import app.dincharya.ui.components.PartTopBar
import java.time.LocalDate

/**
 * The place where each screen is plugged in. A4 and A5 replace the default of their own lines by their screen,
 * for example `val today: … = { TodayScreen(it) }`; nothing else in the navigation has to change.
 */
class Screens(
    // A4: ui/dashboard, ui/calendar
    val today: @Composable (Navigator) -> Unit = { Waiting(R.string.today) },
    /** The date is null when the calendar opens from the bar: today. In a month view it is the first of the month. */
    val calendar: @Composable (Navigator, CalendarView, LocalDate?) -> Unit = { _, _, _ -> Waiting(R.string.calendar) },
    val schedules: @Composable (Navigator) -> Unit = { Waiting(R.string.schedules, it) },
    val schedule: @Composable (Navigator, String) -> Unit = { nav, _ -> Waiting(R.string.schedules, nav) },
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
)

/** Only the title, until the screen exists. */
@Composable
private fun Waiting(@StringRes title: Int, nav: Navigator? = null) =
    Box { PartTopBar(stringResource(title), onBack = nav?.let { { it.back() } }) }
