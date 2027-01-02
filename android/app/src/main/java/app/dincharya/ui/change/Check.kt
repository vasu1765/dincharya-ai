package app.dincharya.ui.change

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.SuggestionChip
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import app.dincharya.R
import app.dincharya.change.Change
import app.dincharya.change.ChangeState
import app.dincharya.change.Overlap
import app.dincharya.change.Preview
import app.dincharya.change.Result
import app.dincharya.change.Trouble
import app.dincharya.change.Version
import app.dincharya.change.Work
import app.dincharya.data.apiJson
import app.dincharya.ui.areas.hidingAmounts
import app.dincharya.ui.calendar.reminders
import app.dincharya.ui.components.AppText
import app.dincharya.ui.components.FactRow
import app.dincharya.ui.components.LinkRow
import app.dincharya.ui.components.LinkWords
import app.dincharya.ui.components.PartTopBar
import app.dincharya.ui.components.ProgressLine
import app.dincharya.ui.components.SecondLine
import app.dincharya.ui.components.words
import app.dincharya.ui.inIndia
import java.time.LocalDate
import java.time.LocalTime
import java.time.OffsetDateTime
import kotlinx.coroutines.delay
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.decodeFromJsonElement
import kotlinx.serialization.json.jsonPrimitive

// The check before anything is saved: DESIGN section 4. The same block stands on its own page and in the Assistant.

/** What can follow a check. Null: there is no such way here. */
internal class After(
    val onSchedule: (String) -> Unit,
    /** Back to what was filled in. */
    val onForm: (() -> Unit)? = null,
    val onAnother: (() -> Unit)? = null,
    val onClose: (() -> Unit)? = null,
    val onDecline: () -> Unit = {},
)

/** True while there is something for [CheckPage] to show. */
internal val ChangeState.hasCheck get() = preview != null || saved != null || said != null

/** The check as a page. Back leads to where it was opened; while the result is not known it leaves, and Today shows the result. */
@Composable
internal fun CheckPage(change: Change, hide: Boolean, today: LocalDate, after: After, onBack: () -> Unit) {
    BackHandler(onBack = onBack)
    Column(Modifier.fillMaxSize()) {
        val india = java.time.ZoneId.of("Asia/Kolkata")
        val zone = if (java.time.ZoneId.systemDefault().rules == india.rules) "" else " · IST"
        PartTopBar(stringResource(R.string.check) + zone, onBack = onBack)
        Column(Modifier.fillMaxWidth().verticalScroll(rememberScrollState()).padding(bottom = 24.dp)) {
            CheckBlock(change, hide, today, after, Modifier.padding(horizontal = 16.dp))
        }
    }
}

@Composable
internal fun CheckBlock(change: Change, hide: Boolean, today: LocalDate, after: After, modifier: Modifier = Modifier) = Column(modifier.fillMaxWidth()) {
    val state = change.state
    state.saved?.let { Saved(it, state, hide, today, after) }
    state.said?.let { Said(it, hide, change) }
    TroubleText(state, Modifier.padding(bottom = 8.dp))
    state.preview?.let { PreviewCard(it, state, hide, today, change, after) }
    WorkText(change)
}

@Composable
private fun PreviewCard(shown: Preview, state: ChangeState, hide: Boolean, today: LocalDate, change: Change, after: After) = Column(
    Modifier.fillMaxWidth().border(1.dp, MaterialTheme.colorScheme.outline, MaterialTheme.shapes.medium).padding(vertical = 12.dp),
) {
    val space = Modifier.padding(horizontal = 16.dp)
    val unsure = state.work == Work.Unsure                               // then nobody knows, and there is nothing to press
    if (!unsure) SecondLine(stringResource(R.string.not_saved_yet), space)
    AppText(titleOf(shown).hidingAmounts(hide), space.padding(vertical = 4.dp).semantics { heading() }, MaterialTheme.typography.headlineSmall)
    val new = shown.after?.version()
    val facts = new != null && shown.operation in setOf("create", "change")
    if (facts) Facts(shown.before?.version(), new, hide, today)
    val told = facts || Happens(shown, shown.before?.version(), new, today)
    // the bot's own text is always complete: without the lines above, and for an end that they do not show
    if (!told || facts && !new.endless && new.dates.size != 1) AppText(shown.text.hidingAmounts(hide), space.padding(vertical = 6.dp))
    if (shown.overlaps.isNotEmpty()) {
        AppText(
            stringResource(R.string.overlaps_title) + " (" + shown.overlaps.size + ")", space.padding(top = 10.dp, bottom = 2.dp).semantics { heading() },
            MaterialTheme.typography.titleMedium, MaterialTheme.colorScheme.error,
        )
        for (one in shown.overlaps) AppText(overlap(one, hide, today), space.padding(vertical = 2.dp))
    }
    for (note in shown.notes) SecondLine(note.hidingAmounts(hide), space.padding(top = 8.dp))
    if (unsure) return@Column
    val cancels = shown.operation == "cancel"
    TwoButtons(
        stringResource(if (cancels) R.string.keep_editing else R.string.dont_save), { change.decline(); after.onDecline() },
        when {
            !shown.canConfirm -> null
            cancels -> stringResource(R.string.cancel_it)
            shown.overlaps.isNotEmpty() -> stringResource(R.string.save_anyway)
            else -> stringResource(R.string.confirm)
        },
        change::confirm, enabled = state.work == Work.Idle, modifier = space.padding(top = 16.dp),
    )
    after.onForm?.let { LinkRow(stringResource(if (shown.overlaps.isEmpty()) R.string.back_to_form else R.string.change_time), it) }
    SecondLine(stringResource(R.string.answer_until, words().moment(shown.expires.inIndia(), today)), space.padding(top = 4.dp))
}

/** What a change of a whole schedule or of one date does, in the words of the app. False: [Preview.text] has to say it. */
@Composable
private fun Happens(shown: Preview, old: Version?, new: Version?, today: LocalDate): Boolean {
    val words = words()
    val space = Modifier.padding(16.dp, 6.dp)
    when (shown.operation) {
        "cancel", "pause", "resume" -> {
            AppText(old?.repeatText ?: return false, space, MaterialTheme.typography.titleMedium)
            val once = old.repeat?.get("kind")?.jsonPrimitive?.contentOrNull == "once"
            AppText(stringResource(when (shown.operation) {
                "cancel" -> if (once) R.string.does_cancel_once else R.string.does_cancel
                "pause" -> R.string.does_pause
                else -> R.string.does_resume
            }), space)
        }
        "skip", "move", "restore" -> {
            fun at(one: OffsetDateTime) = one.inIndia().let { "${words.longDay(it.toLocalDate())}, ${words.time(it)}" }     // with its day, also today
            val from = at(old?.starts ?: return false)
            val to = new?.starts?.let(::at)
            if (shown.operation != "skip" && to == null) return false
            AppText(if (to == null || to == from) from else stringResource(R.string.was_before, to, from), space, MaterialTheme.typography.titleMedium)
            AppText(stringResource(if (shown.operation == "skip") R.string.does_skip else R.string.does_one), space)
        }
        else -> return false
    }
    return true
}

@Composable
private fun titleOf(shown: Preview): String {
    val name = shown.title ?: return stringResource(R.string.check)
    val sentence = when (shown.operation) {
        "pause" -> R.string.op_pause
        "resume" -> R.string.op_resume
        "cancel" -> R.string.op_cancel
        "skip" -> R.string.op_skip
        "move" -> R.string.op_move
        "restore" -> R.string.op_restore
        else -> return name
    }
    return stringResource(sentence, name)
}

private fun JsonObject.version(): Version? = runCatching { apiJson.decodeFromJsonElement<Version>(this) }.getOrNull()

/** Of a change only the lines that differ: "5:00 PM, was 5:30 PM". */
@Composable
private fun Facts(old: Version?, new: Version, hide: Boolean, today: LocalDate) {
    val words = words()
    @Composable
    fun line(name: Int, value: @Composable (Version) -> String?) {
        val now = value(new) ?: return
        val before = old?.let { value(it) ?: "" }
        if (before == now) return
        FactRow(stringResource(name), if (before.isNullOrEmpty()) now else stringResource(R.string.was_before, now, before))
    }
    if (old != null) line(R.string.name_of_schedule) { it.title?.hidingAmounts(hide) }
    val dates = new.dates.ifEmpty { listOfNotNull(new.first) }
    if (old != null || new.endless || dates.size != 1) line(R.string.pick_repeat) { it.repeatText }   // once: the date says it
    line(R.string.pick_time) { one ->
        one.time?.let(LocalTime::parse)?.let { from ->
            one.durationMinutes?.let { stringResource(R.string.from_to, words.time(from), words.time(from.plusMinutes(it.toLong()))) } ?: words.time(from)
        }
    }
    if (dates.isNotEmpty()) FactRow(
        stringResource(if (dates.size == 1) R.string.pick_date else R.string.first_dates),
        dates.joinToString("; ") { words.longDay(it.inIndia().toLocalDate()) },
    )
    line(R.string.pick_reminders) { one -> one.remindersBefore?.let { reminders(it) } }
}

@Composable
private fun overlap(one: Overlap, hide: Boolean, today: LocalDate): String {
    val words = words()
    val from = one.starts.inIndia()
    val time = one.ends?.let { stringResource(R.string.from_to, words.time(from), words.time(it.inIndia())) } ?: words.time(from)
    return "${words.longDay(from.toLocalDate())}, $time, ${one.title.hidingAmounts(hide)}"
}

/** A link whose words begin where the text above it begins. */
@Composable
internal fun EdgeLink(text: String, onClick: () -> Unit) = Row(
    Modifier.fillMaxWidth().clickable(onClick = onClick).heightIn(min = 48.dp), verticalAlignment = Alignment.CenterVertically,
) { LinkWords(text) }

@Composable
private fun Saved(saved: Result.Saved, state: ChangeState, hide: Boolean, today: LocalDate, after: After) = Column(
    Modifier.fillMaxWidth().semantics { liveRegion = LiveRegionMode.Polite },
) {
    AppText(
        stringResource(if (saved.repeated) R.string.saved_already else R.string.saved_plain), Modifier.semantics { heading() }, MaterialTheme.typography.headlineSmall,
    )
    AppText(saved.text.hidingAmounts(hide), Modifier.padding(top = 6.dp))
    state.savedAt?.let { SecondLine(stringResource(R.string.confirmed_at, words().moment(it.inIndia(), today)), Modifier.padding(top = 6.dp, bottom = 8.dp)) }
    val id = saved.scheduleId
    if (id != null && saved.outcome != "cancelled") EdgeLink(stringResource(R.string.open_schedule), { after.onSchedule(id) })
    after.onAnother?.let { EdgeLink(stringResource(R.string.add_another), it) }
    after.onClose?.let { EdgeLink(stringResource(R.string.close), it) }
}

/** Only the question, for the form, which stays below it. */
@Composable
internal fun CheckSaid(change: Change, modifier: Modifier = Modifier) { change.state.said?.let { Column(modifier) { Said(it, false, change) } } }

/** A question of the laptop, or an answer with buttons such as Undo. */
@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun Said(said: Result.Said, hide: Boolean, change: Change) {
    AppText(said.text.hidingAmounts(hide), Modifier.semantics { liveRegion = LiveRegionMode.Polite })
    FlowRow(Modifier.fillMaxWidth().padding(vertical = 8.dp), Arrangement.spacedBy(8.dp)) {
        for (option in said.options) SuggestionChip(
            { change.choose(option) }, { AppText(option.label, Modifier.padding(vertical = 4.dp), MaterialTheme.typography.titleMedium) },
            Modifier.heightIn(min = 48.dp), enabled = change.state.work == Work.Idle, shape = MaterialTheme.shapes.medium,
        )
    }
}

/** What went wrong, in one place for every page. [stays]: something typed stays where it is. */
@Composable
internal fun TroubleText(state: ChangeState, modifier: Modifier = Modifier, stays: Boolean = false) {
    val trouble = state.trouble ?: return
    val sentence = when (trouble) {
        Trouble.Offline -> stringResource(R.string.t_offline)
        Trouble.ServiceAway -> stringResource(R.string.t_service_away)
        Trouble.NotConnected -> stringResource(R.string.t_not_connected)
        Trouble.BotOff -> stringResource(R.string.problem_bot_off)
        Trouble.NotRun -> stringResource(R.string.t_not_run)
        Trouble.Expired -> stringResource(R.string.t_expired)
        Trouble.Changed -> stringResource(R.string.t_changed)
        Trouble.Closed -> stringResource(R.string.t_closed)
        Trouble.Gone -> stringResource(R.string.t_gone)
        Trouble.NeedsChoice -> stringResource(R.string.t_needs_choice, stringResource(R.string.settings_lunar))
        Trouble.Internal -> stringResource(R.string.t_internal)
        Trouble.Refused -> state.message?.ifBlank { null } ?: stringResource(R.string.t_internal)
    }
    val more = when {
        state.preview != null && (trouble == Trouble.Expired || trouble == Trouble.Changed) -> " " + stringResource(R.string.t_new_preview)
        stays && trouble in listOf(Trouble.Offline, Trouble.ServiceAway, Trouble.NotConnected, Trouble.BotOff, Trouble.NeedsChoice) -> " " + stringResource(R.string.entries_stay)
        else -> ""
    }
    MissingText(sentence + more, modifier)
}

/** "Still working on it" after a second; after a broken connection that the result is not known. */
@Composable
internal fun WorkText(change: Change, modifier: Modifier = Modifier) {
    val work = change.state.work
    if (work == Work.Idle) return
    Column(modifier.fillMaxWidth().padding(top = 10.dp)) {
        ProgressLine()
        if (work == Work.Unsure) {
            if (change.state.serviceAway) AppText("${stringResource(R.string.link_service_away)} ${stringResource(R.string.link_tries)}", Modifier.padding(top = 8.dp))
            AppText(stringResource(R.string.unsure_saved), Modifier.padding(top = 8.dp).semantics { liveRegion = LiveRegionMode.Polite })
            EdgeLink(stringResource(R.string.ask_now), change::askNow)
        } else {
            var long by remember { mutableStateOf(false) }
            LaunchedEffect(Unit) { delay(1_000); long = true }
            if (long) SecondLine(stringResource(R.string.still_working), Modifier.padding(top = 8.dp).semantics { liveRegion = LiveRegionMode.Polite })
        }
    }
}
