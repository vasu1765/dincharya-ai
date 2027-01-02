package app.dincharya.ui.settings

import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import app.dincharya.R
import app.dincharya.data.AppData
import app.dincharya.data.ConnectionState
import app.dincharya.data.Health
import app.dincharya.data.Language
import app.dincharya.data.Loaded
import app.dincharya.data.LunarConvention
import app.dincharya.data.Parts
import app.dincharya.data.Problem
import app.dincharya.data.SavedSettings
import app.dincharya.ui.Navigator
import app.dincharya.ui.Routes
import app.dincharya.ui.areas.Scrolling
import app.dincharya.ui.areas.asOf
import app.dincharya.ui.areas.savedAsOf
import app.dincharya.ui.change.Setting
import app.dincharya.ui.components.ActionRow
import app.dincharya.ui.components.AppText
import app.dincharya.ui.components.DataStatus
import app.dincharya.ui.components.FactRow
import app.dincharya.ui.components.LinkRow
import app.dincharya.ui.components.LoadingLines
import app.dincharya.ui.components.Part
import app.dincharya.ui.components.PartTopBar
import app.dincharya.ui.components.RowDivider
import app.dincharya.ui.components.Screen
import app.dincharya.ui.components.ScreenState
import app.dincharya.ui.components.SecondLine
import app.dincharya.ui.components.SettingsGroup
import app.dincharya.ui.components.StaleBanner
import app.dincharya.ui.components.TelegramHint
import app.dincharya.ui.components.rememberNow
import app.dincharya.ui.components.words
import app.dincharya.ui.inIndia
import app.dincharya.ui.loaded
import app.dincharya.ui.status
import java.time.LocalDate
import java.time.LocalDateTime
import java.time.OffsetDateTime
import kotlinx.coroutines.NonCancellable
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

/** Is everything working, and how is it set. The first and the last block work without a connection too. */
@Composable
fun SettingsScreen(data: AppData, nav: Navigator) {
    val connection by data.connections.state.collectAsStateWithLifecycle()
    val lastSaved by data.connections.lastSaved.collectAsStateWithLifecycle()
    val health by loaded(data) { data.repository.health() }
    val saved by loaded(data) { data.repository.settings() }
    val now = rememberNow(data.clock)
    val today = now.toLocalDate()
    Screen(
        { PartTopBar(stringResource(R.string.settings)) },
        ScreenState.Ready(connection, DataStatus(loading = connection?.hasToken == true && (health.loading || saved.loading))),
        today, data.repository::refresh, { nav.open(Routes.CONNECTION) },
    ) { state ->
        Scrolling {
            if (state != null) {
                ConnectionGroup(state, health, lastSaved, today) { nav.open(Routes.CONNECTION) }
                RowDivider()
            }
            if (state?.hasToken == true) {
                listOfNotNull(health.status().offlineAsOf, saved.status().offlineAsOf).minOrNull()?.let { StaleBanner(it, today) }
                SettingsGroup(stringResource(R.string.settings_laptop_group).asOf(health.savedAsOf(), today)) {
                    Answered(health) { HealthRows(it, health.savedAsOf(), now) { nav.open(Routes.STATUS) } }
                }
                RowDivider()
                SettingsGroup(stringResource(R.string.settings_saved_group).asOf(saved.savedAsOf(), today)) { Answered(saved) { SavedRows(it, nav) } }
                RowDivider()
            }
            SettingsGroup(stringResource(R.string.settings_phone_group)) {
                LinkRow(stringResource(R.string.reminders_title), { nav.open(Routes.PHONE_REMINDERS) }, Modifier.fillMaxWidth())
                PhoneSettingsRows(data.choices)
                DeleteSavedData(data, lastSaved, today)
                FactRow(stringResource(R.string.settings_version), appVersion())
            }
        }
    }
}

@Composable
private fun ConnectionGroup(state: ConnectionState, health: Loaded<Health>, lastSaved: OffsetDateTime?, today: LocalDate, onConnect: () -> Unit) =
    SettingsGroup(stringResource(R.string.settings_connection)) {
        if (state.hasToken) FactRow(
            stringResource(R.string.settings_laptop),
            stringResource(
                when (health.problem) {
                    null -> if (health.loading || health.data == null) R.string.loading else R.string.connected
                    Problem.NotReachable, Problem.NotConnected -> R.string.offline
                    Problem.TokenRefused -> R.string.settings_token_refused
                    else -> R.string.settings_laptop_trouble
                },
            ),
        )
        if (state.hasToken) FactRow(stringResource(R.string.settings_last_read), if (lastSaved == null) stringResource(R.string.settings_not_yet) else moment(lastSaved, today))
        FactRow(stringResource(R.string.settings_token), stringResource(if (state.hasToken) R.string.settings_token_saved else R.string.settings_token_missing))
        LinkRow(stringResource(if (state.hasToken) R.string.settings_connect_again else R.string.connect), onConnect)
    }

/** One block of the laptop: its data, or why there is none. */
@Composable
private fun <T> Answered(answer: Loaded<T>, content: @Composable (T) -> Unit) {
    val value = answer.data
    when {
        value != null -> content(value)
        answer.problem == null -> LoadingLines()
        else -> AppText(
            if (answer.problem == Problem.NotReachable) stringResource(R.string.areas_not_read) else answer.problem.inWords(),
            Modifier.padding(16.dp, 4.dp),
        )
    }
}

@Composable
private fun HealthRows(health: Health, asOf: LocalDateTime?, now: LocalDateTime, onDetails: () -> Unit) {
    val today = now.toLocalDate()
    FactRow(stringResource(R.string.settings_bot), health.bot.inWords().asOf(asOf, today))
    health.reminders?.let {
        FactRow(stringResource(R.string.settings_waiting), "${it.dueNow}")
        FactRow(stringResource(R.string.settings_unconfirmed), stringResource(R.string.settings_in_seven_days, "${it.unconfirmed}"))
    }
    FactRow(stringResource(R.string.settings_backup), backupTime(health.maintenanceAt, today))
    ApprovalRow(health.approvalEnds, now)
    LinkRow(stringResource(R.string.settings_details), onDetails)
}

@Composable
private fun SavedRows(settings: SavedSettings, nav: Navigator) {
    fun opens(setting: Setting): (() -> Unit)? = if (settings.revision == null) null else ({ nav.open(setting.route) })
    val none = stringResource(R.string.settings_not_chosen)
    FactRow(
        stringResource(R.string.settings_language),
        when (settings.language) {
            Language.En -> "English"
            Language.Hi -> "हिन्दी"
            Language.Hinglish -> "Hinglish"
            Language.Other -> stringResource(R.string.not_available)
        },
        onClick = opens(Setting.Language),
    )
    FactRow(
        stringResource(R.string.settings_lunar),
        when (settings.lunarConvention) {
            LunarConvention.Purnimanta -> stringResource(R.string.settings_purnimanta)
            LunarConvention.Amanta -> stringResource(R.string.settings_amanta)
            LunarConvention.Other -> stringResource(R.string.not_available)
            null -> none
        },
        onClick = opens(Setting.Lunar),
    )
    FactRow(stringResource(R.string.settings_reminders), settings.remindersBefore?.let { remindersBefore(it) } ?: none, onClick = opens(Setting.Reminders))
    FactRow(stringResource(R.string.settings_usual_length), settings.usualMinutes?.let { words().duration(it) } ?: none, onClick = opens(Setting.Length))
    FactRow(stringResource(R.string.settings_morning), settings.morningMessage?.let { words().time(it) } ?: none, onClick = opens(Setting.Morning))
    FactRow(stringResource(R.string.settings_parts), partsOn(settings.parts), onClick = opens(Setting.Parts))
    FactRow(stringResource(R.string.settings_place), settings.place)
    if (settings.revision == null) TelegramHint(stringResource(R.string.settings_hint))
    else SecondLine(stringResource(R.string.settings_shared_note), Modifier.padding(16.dp, 4.dp))
}

/** 15 min before, at start */
@Composable
private fun remindersBefore(minutes: List<Int>): String {
    val words = words()
    val start = stringResource(R.string.settings_at_start)
    return minutes.sortedDescending().map { if (it == 0) start else stringResource(R.string.settings_before, words.duration(it)) }
        .joinToString(", ").ifEmpty { stringResource(R.string.settings_none) }
}

@Composable
private fun partsOn(parts: Parts): String = Part.entries.filter {
    when (it) {
        Part.Learning -> parts.learning
        Part.Routines -> parts.routines
        Part.Bills -> parts.bills
        Part.Reflection -> parts.reflection
    }
}.map { stringResource(it.title) }.joinToString(", ").ifEmpty { stringResource(R.string.settings_none) }

@Composable
private fun DeleteSavedData(data: AppData, lastSaved: OffsetDateTime?, today: LocalDate) {
    val scope = rememberCoroutineScope()
    var asks by rememberSaveable { mutableStateOf(false) }
    val title = stringResource(R.string.settings_delete)
    if (lastSaved == null) return FactRow(stringResource(R.string.settings_saved_data), stringResource(R.string.settings_none))
    val at = lastSaved.inIndia()
    ActionRow(title, stringResource(R.string.settings_delete_note, words().run { "${relative(at.toLocalDate(), today)}, ${time(at)}" }), { asks = true })
    if (asks) AskFirst(
        title, stringResource(R.string.settings_delete_question), stringResource(R.string.settings_delete_do),
        onNo = { asks = false }, onYes = { asks = false; scope.launch { withContext(NonCancellable) { data.connections.deleteSavedData() } } },
    )
}

/** Before something is lost. */
@Composable
internal fun AskFirst(title: String, text: String, yes: String, onNo: () -> Unit, onYes: () -> Unit) = AlertDialog(
    onDismissRequest = onNo,
    title = { AppText(title, style = MaterialTheme.typography.titleLarge) },
    text = { AppText(text) },
    confirmButton = { DialogButton(yes, onYes) },
    dismissButton = { DialogButton(stringResource(R.string.settings_cancel), onNo) },
    containerColor = MaterialTheme.colorScheme.surfaceContainer,
)

@Composable
private fun DialogButton(text: String, onClick: () -> Unit) =
    TextButton(onClick, Modifier.heightIn(min = 48.dp)) { AppText(text, style = MaterialTheme.typography.labelLarge) }

@Composable
private fun appVersion(): String {
    val context = LocalContext.current
    return remember(context) { context.packageManager.getPackageInfo(context.packageName, 0).versionName.orEmpty() }
}
