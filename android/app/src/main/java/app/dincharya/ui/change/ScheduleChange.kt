@file:UseSerializers(DateText::class, TimeText::class)

package app.dincharya.ui.change

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.MaterialTheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import androidx.lifecycle.SavedStateHandle
import androidx.lifecycle.ViewModel
import androidx.lifecycle.createSavedStateHandle
import androidx.lifecycle.viewModelScope
import androidx.lifecycle.viewmodel.compose.viewModel
import app.dincharya.R
import app.dincharya.change.Change
import app.dincharya.change.Changes
import app.dincharya.change.Work
import app.dincharya.change.changes
import app.dincharya.core.IST
import app.dincharya.data.AppData
import app.dincharya.data.Appointment
import app.dincharya.data.ChangedDate
import app.dincharya.data.ChangedKind
import app.dincharya.data.DateText
import app.dincharya.data.Schedule
import app.dincharya.data.ScheduleKind
import app.dincharya.data.ScheduleState
import app.dincharya.data.TimeText
import app.dincharya.data.apiJson
import app.dincharya.ui.Navigator
import app.dincharya.ui.Routes
import app.dincharya.ui.components.AppIcon
import app.dincharya.ui.components.AppText
import app.dincharya.ui.components.PartTopBar
import app.dincharya.ui.components.SectionTitle
import app.dincharya.ui.components.TitleAndLines
import app.dincharya.ui.components.words
import app.dincharya.ui.inIndia
import java.time.LocalDate
import java.time.LocalTime
import java.time.OffsetDateTime
import java.time.format.DateTimeFormatter
import kotlinx.serialization.Serializable
import kotlinx.serialization.UseSerializers
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put

// What can be done with a schedule that exists: one date, or all of them.

/** One date on its way to another day or time. [starts] is the instant as the API wrote it. */
@Serializable
internal data class Move(val starts: String, val date: LocalDate, val time: LocalTime) {
    val to: OffsetDateTime get() = date.atTime(time).atZone(IST).toOffsetDateTime()
}

/** With seconds, as the API writes it. */
private fun OffsetDateTime.asText() = DateTimeFormatter.ISO_OFFSET_DATE_TIME.format(this)

internal class ScheduleModel(private val handle: SavedStateHandle, changes: Changes, data: AppData) : ViewModel() {
    val change = Change(changes, viewModelScope, data.clock, handle) { move(null); data.repository.refresh() }
    var move by mutableStateOf(handle.get<String>("move")?.let { apiJson.decodeFromString(Move.serializer(), it) })
        private set

    fun move(next: Move?) { move = next; handle["move"] = next?.let { apiJson.encodeToString(Move.serializer(), it) } }

    fun all(kind: String, one: Schedule) =
        change.start(kind, buildJsonObject { put("schedule_id", one.id); put("revision", one.revision) }, one.title)
    fun date(kind: String, one: Schedule, starts: String, to: OffsetDateTime? = null) = change.start(
        kind, buildJsonObject { put("schedule_id", one.id); put("starts", starts); if (to != null) put("to", to.asText()) }, one.title,
    )
}

@Composable
internal fun scheduleModel(data: AppData): ScheduleModel {
    val changes = changes(data)
    return viewModel { ScheduleModel(createSavedStateHandle(), changes, data) }
}

/** The check or the page for the new time, in the place of the schedule. False: show the schedule. */
@Composable
internal fun changingSchedule(model: ScheduleModel, one: Schedule?, hide: Boolean, today: LocalDate, nav: Navigator): Boolean {
    val state = model.change.state
    val move = model.move
    if (state.hasCheck) CheckPage(
        model.change, hide, today,
        After(
            onSchedule = { if (it == one?.id) model.change.clear() else nav.replace(Routes.schedule(it)) },
            onForm = if (move != null && state.saved == null) model.change::backToForm else null,
            onClose = { if (state.saved?.outcome == "cancelled") nav.back() else model.change.clear() },
        ),
        onBack = {
            when {
                state.work != Work.Idle || state.saved?.outcome == "cancelled" -> nav.back()
                state.preview == null -> model.change.clear()
                move != null -> model.change.backToForm()
                else -> model.change.decline()
            }
        },
    )
    else if (move != null && one != null) MovePage(model, one, move, today)
    else return false
    return true
}

@Composable
private fun MovePage(model: ScheduleModel, one: Schedule, move: Move, today: LocalDate) {
    val words = words()
    var picks by rememberSaveable { mutableStateOf<String?>(null) }
    val back = { model.move(null); model.change.clear() }
    BackHandler(onBack = back)
    Column(Modifier.fillMaxSize()) {
        PartTopBar(stringResource(R.string.move_date), onBack = back)
        Column(Modifier.weight(1f).fillMaxWidth().verticalScroll(rememberScrollState())) {
            val old = OffsetDateTime.parse(move.starts).inIndia()
            AppText(stringResource(R.string.move_from, "${words.shortDate(old.toLocalDate(), today)}, ${words.time(old)}"), Modifier.padding(16.dp, 8.dp))
            PickRow(stringResource(R.string.pick_date), words.shortDate(move.date, today), { picks = "date" })
            PickRow(stringResource(R.string.pick_time), words.time(move.time), { picks = "time" })
            TroubleText(model.change.state, Modifier.padding(16.dp, 8.dp), stays = true)
            WorkText(model.change, Modifier.padding(horizontal = 16.dp))
        }
        BottomButton(stringResource(R.string.preview), model.change.state.work == Work.Idle) { model.date("date.move", one, move.starts, move.to) }
    }
    when (picks) {
        "date" -> DateDialog(move.date, today, { picks = null }) { picks = null; model.move(move.copy(date = it)) }
        "time" -> TimeDialog(move.time, { picks = null }) { picks = null; model.move(move.copy(time = it)) }
    }
}

/** The actions below the facts. [date]: the date that was opened, or the next one; null when it is not known. */
@Composable
internal fun ScheduleActions(model: ScheduleModel, one: Schedule, date: Appointment?, now: OffsetDateTime, nav: Navigator) = Column {
    TroubleText(model.change.state, Modifier.padding(16.dp, 8.dp))
    WorkText(model.change, Modifier.padding(horizontal = 16.dp))
    val words = words()
    val once = one.kind == ScheduleKind.Once
    if (date != null && !once && one.state == ScheduleState.Active && date.starts > now && !date.done) {
        val at = date.starts.inIndia()
        SectionTitle(stringResource(R.string.this_date, words.shortDate(at.toLocalDate(), now.inIndia().toLocalDate())))
        val starts = date.starts.asText()
        val moved = one.changed?.any { it.kind == ChangedKind.Moved && it.starts.isEqual(date.starts) } ?: (one.time != null && at.toLocalTime() != one.time)
        if (!date.cancelled) {
            ActionLine(R.drawable.event, stringResource(R.string.move_date), stringResource(R.string.move_note)) {
                model.change.clear()
                model.move(Move(starts, at.toLocalDate(), at.toLocalTime()))
            }
            ActionLine(R.drawable.skip_next, stringResource(R.string.skip_date), stringResource(R.string.skip_note)) { model.date("date.skip", one, starts) }
        }
        if (date.cancelled || moved) ActionLine(R.drawable.undo, stringResource(R.string.bring_back), stringResource(R.string.bring_back_note)) {
            model.date("date.restore", one, starts)
        }
    }
    if (once) Spacer(Modifier.padding(top = 12.dp)) else SectionTitle(stringResource(R.string.all_dates))
    val lunar = one.kind == ScheduleKind.Lunar
    if (one.state == ScheduleState.Active) {
        ActionLine(
            R.drawable.edit_note, stringResource(R.string.change_it), stringResource(if (lunar) R.string.change_note_lunar else R.string.change_note),
            if (lunar) null else ({ nav.open(Routes.changeSchedule(one.id)) }),
        )
        if (!once) ActionLine(R.drawable.pause, stringResource(R.string.pause_it), stringResource(R.string.pause_note)) { model.all("schedule.pause", one) }
    }
    if (one.state == ScheduleState.Paused) ActionLine(R.drawable.play_arrow, stringResource(R.string.resume_it), null) { model.all("schedule.resume", one) }
    if (one.state != ScheduleState.Other) ActionLine(R.drawable.close, stringResource(R.string.cancel_it), stringResource(R.string.cancel_note)) { model.all("schedule.cancel", one) }
}

/** One of the dates ahead that differ from the rule, with its way back. */
@Composable
internal fun ChangedDateLine(model: ScheduleModel, one: Schedule, date: ChangedDate, today: LocalDate) {
    val words = words()
    fun at(moment: OffsetDateTime) = moment.inIndia().let { "${words.shortDate(it.toLocalDate(), today)}, ${words.time(it)}" }
    val now = if (date.kind == ChangedKind.Skipped) stringResource(R.string.skipped_date) else stringResource(R.string.move_from, at(date.starts))
    ActionLine(R.drawable.undo, stringResource(R.string.bring_back_date, at(date.backTo)), now) { model.date("date.restore", one, date.starts.asText()) }
}

/** An icon, what happens, and what it means. Null [onClick]: only said. */
@Composable
internal fun ActionLine(icon: Int, title: String, note: String?, onClick: (() -> Unit)?) = Row(
    Modifier.fillMaxWidth().then(if (onClick == null) Modifier else Modifier.clickable(role = Role.Button, onClick = onClick))
        .heightIn(min = 56.dp).padding(16.dp, 8.dp).semantics(mergeDescendants = true) {},
    verticalAlignment = Alignment.CenterVertically,
) {
    AppIcon(icon, tint = MaterialTheme.colorScheme.onSurfaceVariant)
    Spacer(Modifier.width(16.dp))
    TitleAndLines(title, listOfNotNull(note), Modifier.weight(1f))
}
