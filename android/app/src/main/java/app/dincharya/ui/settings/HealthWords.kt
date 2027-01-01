package app.dincharya.ui.settings

import androidx.compose.runtime.Composable
import androidx.compose.ui.res.stringResource
import app.dincharya.R
import app.dincharya.data.Bot
import app.dincharya.data.Check
import app.dincharya.data.Problem
import app.dincharya.ui.components.FactRow
import app.dincharya.ui.components.TelegramHint
import app.dincharya.ui.components.words
import app.dincharya.ui.inIndia
import java.time.LocalDate
import java.time.LocalDateTime
import java.time.OffsetDateTime
import java.time.temporal.ChronoUnit

// What Settings and "All details" both say about the laptop.

@Composable
internal fun Bot?.inWords(): String = stringResource(
    when {
        this == null -> R.string.not_available
        receiving && sending -> R.string.settings_bot_running
        receiving -> R.string.settings_bot_only_receiving
        sending -> R.string.settings_bot_only_sending
        else -> R.string.settings_bot_stopped
    },
)

@Composable
internal fun moment(at: OffsetDateTime?, today: LocalDate): String =
    at?.let { words().moment(it.inIndia(), today) } ?: stringResource(R.string.not_available)

/** The same with the day always: Thu, 4 Mar, 3:05 AM. */
@Composable
internal fun backupTime(at: OffsetDateTime?, today: LocalDate): String {
    val words = words()
    return at?.inIndia()?.let { "${words.shortDate(it.toLocalDate(), today)}, ${words.time(it)}" } ?: stringResource(R.string.not_available)
}

/** A number, or "none": the laptop has counted, so this is no missing fact. */
@Composable
internal fun count(number: Int): String = if (number == 0) stringResource(R.string.settings_none) else number.toString()

/** The end of the seven-day approval; from five days before with the days that are left and what to do. */
@Composable
internal fun ApprovalRow(ends: OffsetDateTime?, now: LocalDateTime) {
    val name = stringResource(R.string.settings_approval)
    if (ends == null) return FactRow(name, stringResource(R.string.not_available))
    val end = ends.inIndia()
    val today = now.toLocalDate()
    val day = words().shortDate(end.toLocalDate(), today)
    if (end <= now) FactRow(name, stringResource(R.string.settings_approval_ended, words().moment(end, today)))
    else if (ChronoUnit.HOURS.between(now, end) < 5 * 24) {
        val left = ChronoUnit.DAYS.between(today, end.toLocalDate())
        FactRow(name, "$day · " + if (left < 2) words().relative(end.toLocalDate(), today) else stringResource(R.string.settings_in_days, left.toInt()))
    } else return FactRow(name, day)
    TelegramHint(stringResource(R.string.settings_renew))
}

/** When it passed, or that it failed and when it passed before. */
@Composable
internal fun Check.inWords(today: LocalDate): String = when {
    at == null -> stringResource(R.string.settings_not_yet)
    !failed -> stringResource(R.string.settings_passed, moment(at, today))
    passedAt == null -> stringResource(R.string.settings_failed, moment(at, today))
    else -> stringResource(R.string.settings_failed_since, moment(at, today), moment(passedAt, today))
}

/** What went wrong with the laptop, and what to do. */
@Composable
internal fun Problem.inWords(): String = stringResource(
    when (this) {
        Problem.NotConnected -> R.string.settings_problem_no_token
        Problem.NotReachable -> R.string.settings_problem_not_reachable
        Problem.TokenRefused -> R.string.settings_problem_token
        Problem.DatabaseAway -> R.string.settings_problem_database
        Problem.NotReady -> R.string.settings_problem_not_ready
        Problem.BadAddress -> R.string.settings_problem_address
        Problem.CalendarAway, Problem.NotFound, Problem.Unexpected -> R.string.unreadable
    },
)
