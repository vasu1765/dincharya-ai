package app.dincharya.ui.settings

import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import app.dincharya.R
import app.dincharya.data.AppData
import app.dincharya.data.DatabaseState
import app.dincharya.data.ReminderHealth
import app.dincharya.data.ReminderState
import app.dincharya.data.TelegramState
import app.dincharya.ui.Navigator
import app.dincharya.ui.Routes
import app.dincharya.ui.areas.Scrolling
import app.dincharya.ui.areas.asOf
import app.dincharya.ui.areas.hidesAmounts
import app.dincharya.ui.areas.hidingAmounts
import app.dincharya.ui.areas.savedAsOf
import app.dincharya.ui.components.FactRow
import app.dincharya.ui.components.PartTopBar
import app.dincharya.ui.components.Screen
import app.dincharya.ui.components.SecondLine
import app.dincharya.ui.components.SettingsGroup
import app.dincharya.ui.components.TitleAndLines
import app.dincharya.ui.components.rememberNow
import app.dincharya.ui.loaded
import app.dincharya.ui.screenState
import java.time.LocalDate
import java.time.LocalDateTime

/** "All details": the bot, its reminders of the last seven days and the work of the laptop at night. */
@Composable
fun StatusScreen(data: AppData, nav: Navigator) {
    val answer by loaded(data) { data.repository.health() }
    val now = rememberNow(data.clock)
    val today = now.toLocalDate()
    Screen(
        { PartTopBar(stringResource(R.string.settings_laptop_group), onBack = nav::back) },
        answer.screenState(), today, data.repository::refresh, { nav.open(Routes.CONNECTION) },
    ) { health ->
        val saved = answer.savedAsOf()
        Scrolling {
            SettingsGroup(stringResource(R.string.settings_bot).asOf(saved, today)) {
                FactRow(stringResource(R.string.settings_state), health.bot.inWords().asOf(saved, today))
                when (health.bot?.telegram?.state) {
                    TelegramState.Away -> R.string.telegram_away
                    TelegramState.Refused -> if (health.bot?.telegram?.code == 409) R.string.telegram_second else R.string.telegram_refused
                    else -> null
                }?.let { FactRow("Telegram", stringResource(it)) }
                FactRow(
                    stringResource(R.string.settings_database),
                    stringResource(
                        when (health.database) {
                            DatabaseState.Ok -> R.string.settings_bot_running
                            DatabaseState.Unavailable -> R.string.settings_database_away
                            DatabaseState.NotReady -> R.string.settings_database_not_ready
                            DatabaseState.Other -> R.string.not_available
                        },
                    ),
                )
            }
            if (health.reminders != null) Reminders(health.reminders, saved, today, hidesAmounts(data))
            else SettingsGroup(stringResource(R.string.settings_then)) { SecondLine(stringResource(R.string.not_available), Modifier.padding(16.dp, 2.dp)) }
            SettingsGroup(stringResource(R.string.settings_nightly).asOf(saved, today)) {
                FactRow(stringResource(R.string.settings_backup), backupTime(health.maintenanceAt, today))
                FactRow(stringResource(R.string.settings_restore_check), health.restoreCheck?.inWords(today) ?: stringResource(R.string.areas_nothing_recorded))
                FactRow(stringResource(R.string.settings_backup_copy), health.backupCopy?.inWords(today) ?: stringResource(R.string.settings_no_copy))
                ApprovalRow(health.approvalEnds, now)
            }
            SettingsGroup(stringResource(R.string.settings_versions)) {
                FactRow(stringResource(R.string.settings_release), health.release ?: stringResource(R.string.not_available))
                FactRow("API", health.api)
            }
        }
    }
}

@Composable
private fun Reminders(reminders: ReminderHealth, asOf: LocalDateTime?, today: LocalDate, hide: Boolean) {
    // never "Now" above a saved number
    SettingsGroup(stringResource(if (asOf == null) R.string.settings_now else R.string.settings_then).asOf(asOf, today)) {
        FactRow(stringResource(R.string.settings_waiting), "${reminders.dueNow}")
        FactRow(stringResource(R.string.settings_on_hold), "${reminders.datesOnHold}")
        if (reminders.datesOnHold > 0) SecondLine(stringResource(R.string.settings_on_hold_note), Modifier.padding(16.dp, 2.dp))
    }
    SettingsGroup(stringResource(R.string.settings_last_days).asOf(asOf, today)) {
        FactRow(stringResource(R.string.settings_unconfirmed), "${reminders.unconfirmed}")
        FactRow(stringResource(R.string.settings_missed), "${reminders.missed}")
        FactRow(stringResource(R.string.settings_replies), "${reminders.repliesUnconfirmed}")
        FactRow(stringResource(R.string.settings_daily), "${reminders.dailyUnconfirmed}")
        for (event in reminders.events.asReversed()) {
            val kind = when (event.kind) {
                ReminderState.Unconfirmed -> stringResource(R.string.settings_event_unconfirmed)
                ReminderState.Missed -> stringResource(R.string.settings_event_missed)
                else -> null
            }
            TitleAndLines(
                event.title.hidingAmounts(hide), listOf(listOfNotNull(moment(event.starts, today), kind).joinToString(" · ")),
                Modifier.fillMaxWidth().padding(16.dp, 8.dp).semantics(mergeDescendants = true) {},
            )
        }
    }
}
