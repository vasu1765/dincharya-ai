package app.dincharya.ui.change

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardCapitalization
import androidx.compose.ui.text.input.KeyboardType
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
import app.dincharya.data.AppData
import app.dincharya.data.QUESTION_LIMIT
import app.dincharya.data.Schedule
import app.dincharya.data.apiJson
import app.dincharya.ui.Navigator
import app.dincharya.ui.Routes
import app.dincharya.ui.areas.hidesAmounts
import app.dincharya.ui.calendar.reminders
import app.dincharya.ui.components.AppText
import app.dincharya.ui.components.ChoiceRows
import app.dincharya.ui.components.LoadingLines
import app.dincharya.ui.components.PartTopBar
import app.dincharya.ui.components.SecondLine
import app.dincharya.ui.components.SectionTitle
import app.dincharya.ui.components.rememberNow
import app.dincharya.ui.components.words
import app.dincharya.ui.loaded
import app.dincharya.ui.settings.AskFirst
import java.time.LocalDate
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put

internal val Needs.sentence get() = when (this) {
    Needs.Text -> R.string.need_text
    Needs.ShortName -> R.string.need_short_name
    Needs.Date -> R.string.need_date
    Needs.Time -> R.string.need_time
    Needs.Weekday -> R.string.need_weekday
    Needs.MonthDay -> R.string.need_month_day
    Needs.ShortMonths -> R.string.need_short_months
    Needs.Tithi -> R.string.need_tithi
    Needs.Paksha -> R.string.need_paksha
    Needs.EndDate -> R.string.need_end_date
    Needs.EndAfterStart -> R.string.need_end_after_start
}

internal enum class FormPage { Main, Repeat, Length, Reminders }

/**
 * What the owner has entered. It is kept over a turn of the phone, over the end of the app by Android, over a lost connection and
 * over a refusal; only "Discard" and saving end it.
 */
internal class FormModel(private val handle: SavedStateHandle, changes: Changes, data: AppData, date: LocalDate?) : ViewModel() {
    val change = Change(changes, viewModelScope, data.clock, handle) { data.repository.refresh() }
    private var empty = Draft(date = date)

    var draft by mutableStateOf(read("draft") ?: empty)
        private set
    /** The schedule as it was when the form was filled. Null: a new one. */
    var old by mutableStateOf(read("old"))
        private set
    var page by mutableStateOf(FormPage.Main)

    /** What is missing, said only after Preview was pressed. */
    var asked by mutableStateOf(emptyList<Needs>())
        private set
    var unchanged by mutableStateOf(false)
        private set
    private var id = handle.get<String>("id")
    private var revision = handle.get<Int>("revision") ?: 0

    val isTouched get() = draft != (old ?: empty)

    private fun read(name: String) = handle.get<String>(name)?.let { apiJson.decodeFromString(Draft.serializer(), it) }
    private fun keep(name: String, value: Draft) { handle[name] = apiJson.encodeToString(Draft.serializer(), value) }

    fun fill(one: Schedule) {
        if (old != null) return
        val filled = one.draft() ?: return
        old = filled
        keep("old", filled)
        id = one.id
        revision = one.revision
        handle["id"] = one.id
        handle["revision"] = one.revision
        set(filled)
    }

    fun set(next: Draft) {
        draft = next
        unchanged = false
        keep("draft", next)
        if (asked.isNotEmpty()) asked = next.needs()
    }

    fun preview() {
        asked = draft.needs()
        if (asked.isNotEmpty()) return
        val before = old
        when {
            before != null -> draft.changeOf(before, id!!, revision).let { if (it == null) unchanged = true else change.start("schedule.change", it, draft.text) }
            draft.isSentence -> change.start("text.send", buildJsonObject { put("text", draft.text.trim()) }, draft.text.trim())
            else -> change.start("schedule.create", draft.newSchedule(), draft.text.trim())
        }
    }

    fun another() { change.clear(); asked = emptyList(); empty = Draft(); set(empty) }
}

/** A new schedule, or with [id] the change of one. DESIGN section 3. */
@Composable
fun FormScreen(data: AppData, nav: Navigator, id: String?, date: LocalDate?) {
    val changes = changes(data)
    val model = viewModel { FormModel(createSavedStateHandle(), changes, data, date) }
    val today = rememberNow(data.clock).toLocalDate()
    val hide = hidesAmounts(data)
    var leaving by rememberSaveable { mutableStateOf(false) }
    val change = model.change

    if (id != null && model.old == null) {
        val all by loaded(data) { data.repository.schedules() }
        val one = all.data?.schedules?.find { it.id == id }
        LaunchedEffect(one) { one?.let(model::fill) }
        Column(Modifier.fillMaxSize()) {
            PartTopBar(stringResource(R.string.change_it), onBack = nav::back)
            when {
                one != null && one.draft() == null -> AppText(stringResource(R.string.change_note_lunar), Modifier.padding(16.dp, 12.dp))
                one == null && all.data != null -> AppText(stringResource(R.string.schedule_gone), Modifier.padding(16.dp, 12.dp))
                all.problem != null -> AppText(stringResource(R.string.areas_not_read), Modifier.padding(16.dp, 12.dp))
                else -> LoadingLines()
            }
        }
        return
    }

    if (change.state.preview != null || change.state.saved != null) {
        val saved = change.state.saved != null
        val open = { target: String -> nav.replace(Routes.schedule(target)) }
        return CheckPage(
            change, hide, today,
            After(open, onForm = change::backToForm.takeIf { !saved && model.hasForm }, onAnother = model::another.takeIf { id == null }, onClose = nav::back, onDecline = {}),
            onBack = { if (saved || change.state.work != Work.Idle) nav.back() else change.backToForm() },
        )
    }

    val back = {
        when {
            model.page != FormPage.Main -> model.page = FormPage.Main
            model.isTouched -> leaving = true
            else -> nav.back()
        }
    }
    BackHandler(model.page != FormPage.Main || model.isTouched, back)
    Column(Modifier.fillMaxSize()) {
        PartTopBar(
            when (model.page) {
                FormPage.Main -> stringResource(if (id == null) R.string.new_schedule else R.string.change_it)
                FormPage.Repeat -> stringResource(R.string.pick_repeat)
                FormPage.Length -> stringResource(R.string.pick_length)
                FormPage.Reminders -> stringResource(R.string.pick_reminders)
            },
            onBack = back,
        )
        key(model.page) {
            Column(Modifier.weight(1f).fillMaxWidth().verticalScroll(rememberScrollState()).padding(bottom = 24.dp)) {
                when (model.page) {
                    FormPage.Main -> Main(model, data, today)
                    FormPage.Repeat -> RepeatPage(model.draft, today, lunar = model.old == null, model.asked, model::set)
                    FormPage.Length -> LengthPage(model.draft, usual = model.old == null, model::set)
                    FormPage.Reminders -> RemindersPage(model.draft, usual = model.old == null, model::set)
                }
            }
        }
        if (model.page == FormPage.Main) BottomButton(stringResource(R.string.preview), change.state.work == Work.Idle, model::preview)
        else BottomButton(stringResource(R.string.done_choosing)) { model.page = FormPage.Main }
    }
    if (leaving) AskFirst(
        stringResource(R.string.discard_title), stringResource(R.string.discard_text), stringResource(R.string.discard_do),
        onNo = { leaving = false }, onYes = { leaving = false; nav.back() },
    )
}

private val FormModel.hasForm get() = draft.text.isNotBlank()

@Composable
private fun ColumnScope.Main(model: FormModel, data: AppData, today: LocalDate) {
    val draft = model.draft
    val words = words()
    val usual by loaded(data) { data.repository.settings() }
    var picks by rememberSaveable { mutableStateOf<String?>(null) }
    val asNew = model.old == null
    val sentence = asNew && draft.isSentence
    val missing = model.asked
    val field = remember { FocusRequester() }
    LaunchedEffect(Unit) { if (asNew && draft.text.isEmpty()) field.requestFocus() }

    OutlinedTextField(
        draft.text, { model.set(draft.copy(text = it.onlySpaces().replace('\n', ' ').take(QUESTION_LIMIT))) }, Modifier.fillMaxWidth().padding(16.dp, 8.dp).focusRequester(field),
        label = { AppText(stringResource(if (sentence) R.string.what_and_when else R.string.name_of_schedule)) },
        textStyle = MaterialTheme.typography.bodyLarge, maxLines = 6, shape = MaterialTheme.shapes.medium,
        isError = Needs.Text in missing || Needs.ShortName in missing, keyboardOptions = KeyboardOptions(KeyboardCapitalization.Sentences),
    )
    missing.find { it == Needs.Text || it == Needs.ShortName }?.let { MissingText(stringResource(it.sentence), Modifier.padding(horizontal = 16.dp)) }
    if (asNew) SecondLine(stringResource(if (sentence) R.string.one_line_enough else R.string.only_the_name), Modifier.padding(horizontal = 16.dp))
    val block = Modifier.padding(16.dp, 8.dp)
    TroubleText(model.change.state, block, stays = true)
    if (model.unchanged) MissingText(stringResource(R.string.nothing_changed), block)
    CheckSaid(model.change, block)
    WorkText(model.change, Modifier.padding(horizontal = 16.dp))

    if (asNew) SectionTitle(stringResource(R.string.or_choose))
    val notChosen = stringResource(R.string.not_chosen_yet)
    val repeats = draft.repeat.kind != RepeatKind.No
    if (draft.repeat.kind != RepeatKind.Lunar) PickRow(
        stringResource(if (repeats) R.string.pick_start_date else R.string.pick_date),
        draft.date?.let { words.shortDate(it, today) } ?: if (repeats && draft.repeat.kind != RepeatKind.Yearly) stringResource(R.string.next_possible) else notChosen,
        { picks = "date" }, if (Needs.Date in missing) stringResource(R.string.need_date) else null,
    )
    PickRow(stringResource(R.string.pick_time), draft.time?.let(words::time) ?: notChosen, { picks = "time" }, if (Needs.Time in missing) stringResource(R.string.need_time) else null)
    val inRepeat = missing.find { it in draft.repeat.needs(draft.date) }
    PickRow(stringResource(R.string.pick_repeat), draft.repeat.inWords(), { model.page = FormPage.Repeat }, inRepeat?.let { stringResource(it.sentence) })
    PickRow(
        stringResource(R.string.pick_length),
        if (draft.lengthChosen) draft.minutes?.let(words::duration) ?: stringResource(R.string.no_length)
        else usualValue(usual.data?.usualMinutes?.let(words::duration)),
        { model.page = FormPage.Length },
    )
    PickRow(
        stringResource(R.string.pick_reminders), draft.reminders?.let { reminders(it) } ?: usualValue(usual.data?.remindersBefore?.let { reminders(it) }),
        { model.page = FormPage.Reminders },
    )
    when (picks) {
        "date" -> DateDialog(draft.date, today, { picks = null }) { picks = null; model.set(draft.copy(date = it)) }
        "time" -> TimeDialog(draft.time, { picks = null }) { picks = null; model.set(draft.copy(time = it)) }
    }
}

@Composable
private fun usualValue(value: String?) = if (value == null) stringResource(R.string.as_usual) else stringResource(R.string.as_usual_value, value)

internal val LENGTHS = listOf(null, 15, 30, 45, 60)
internal val BEFORE = listOf(0, 5, 15, 30, 60, 1440)

@Composable
private fun LengthPage(draft: Draft, usual: Boolean, onChange: (Draft) -> Unit) {
    val words = words()
    val first = if (usual) 1 else 0
    val known = LENGTHS + listOfNotNull(draft.minutes?.takeIf { it !in LENGTHS })
    ChoiceRows(
        listOfNotNull(if (usual) stringResource(R.string.usual_length) else null) + known.map { it?.let(words::duration) ?: stringResource(R.string.no_length) },
        if (draft.lengthChosen) known.indexOf(draft.minutes) + first else 0,
        { onChange(if (it < first) draft.copy(lengthChosen = false, minutes = null) else draft.copy(lengthChosen = true, minutes = known[it - first])) },
    )
    OtherMinutes { if (it in 1..1440) onChange(draft.copy(lengthChosen = true, minutes = it)) }
}

@Composable
private fun RemindersPage(draft: Draft, usual: Boolean, onChange: (Draft) -> Unit) {
    if (usual) ChoiceRows(
        listOf(stringResource(R.string.usual_reminders), stringResource(R.string.own_reminders)), if (draft.reminders == null) 0 else 1,
        { onChange(draft.copy(reminders = if (it == 0) null else draft.reminders ?: emptyList())) },
    )
    draft.reminders?.let { chosen -> ReminderMarks(chosen) { onChange(draft.copy(reminders = it)) } }
}

/** At most nine, each at most seven days before: the limits of the laptop. */
@Composable
internal fun ReminderMarks(chosen: List<Int>, onChange: (List<Int>) -> Unit) {
    for (minutes in (BEFORE + chosen).distinct().sorted()) MarkRow(reminders(listOf(minutes)), minutes in chosen) { on ->
        if (!on) onChange(chosen - minutes) else if (chosen.size < 9) onChange(chosen + minutes)
    }
    OtherMinutes { if (it in 0..10_080 && it !in chosen && chosen.size < 9) onChange(chosen + it) }
    if (chosen.isEmpty()) SecondLine(stringResource(R.string.no_reminder_marked), Modifier.padding(16.dp, 8.dp))
}

/** A number of its own, taken when the keyboard says so. */
@Composable
internal fun OtherMinutes(onMinutes: (Int) -> Unit) {
    var text by rememberSaveable { mutableStateOf("") }
    OutlinedTextField(
        text, { text = it.filter(Char::isDigit).take(5) }, Modifier.fillMaxWidth().padding(16.dp, 8.dp),
        label = { AppText(stringResource(R.string.other_minutes)) }, singleLine = true, shape = MaterialTheme.shapes.medium,
        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number, imeAction = ImeAction.Done),
        keyboardActions = KeyboardActions { text.toIntOrNull()?.let { onMinutes(it); text = "" } },
        trailingIcon = if (text.isEmpty()) null else ({
            TextButton({ text.toIntOrNull()?.let { onMinutes(it); text = "" } }) { AppText(stringResource(R.string.add), style = MaterialTheme.typography.labelLarge) }
        }),
    )
}
