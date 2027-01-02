package app.dincharya.ui.change

import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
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
import app.dincharya.data.Intercalation
import app.dincharya.data.Language
import app.dincharya.data.LunarConvention
import app.dincharya.data.SavedSettings
import app.dincharya.data.apiJson
import app.dincharya.ui.Navigator
import app.dincharya.ui.Routes
import app.dincharya.ui.components.ChoiceRows
import app.dincharya.ui.components.PartTopBar
import app.dincharya.ui.components.SecondLine
import app.dincharya.ui.components.SectionTitle
import app.dincharya.ui.components.SwitchRow
import app.dincharya.ui.components.rememberNow
import app.dincharya.ui.components.words
import app.dincharya.ui.loaded
import java.time.LocalTime
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.int
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import kotlinx.serialization.json.put

/** The settings of Dincharya that the app can change, one page each. They count for Telegram too. */
enum class Setting(val title: Int) {
    Language(R.string.settings_language), Lunar(R.string.settings_lunar), Reminders(R.string.settings_reminders),
    Length(R.string.settings_usual_length), Morning(R.string.settings_morning), Parts(R.string.settings_parts_title);

    val route get() = Routes.setting(name.lowercase())

    companion object { fun of(name: String) = entries.find { it.name.lowercase() == name } }
}

/** [chosen] holds only what the owner pressed, in the form of `values` in WRITES section 2. */
internal class SettingModel(private val handle: SavedStateHandle, changes: Changes, data: AppData) : ViewModel() {
    val change = Change(changes, viewModelScope, data.clock, handle) { data.repository.refresh() }
    var chosen by mutableStateOf(handle.get<String>("chosen")?.let { apiJson.parseToJsonElement(it).jsonObject } ?: JsonObject(emptyMap()))
        private set

    fun choose(name: String, value: JsonElement) { chosen = JsonObject(chosen + (name to value)); handle["chosen"] = "$chosen" }
    fun preview(revision: Int, title: String) =
        change.start("settings.change", buildJsonObject { put("revision", revision); put("values", chosen) }, title)
}

@Composable
fun SettingScreen(data: AppData, nav: Navigator, name: String) {
    val setting = Setting.of(name) ?: return
    val changes = changes(data)
    val model = viewModel { SettingModel(createSavedStateHandle(), changes, data) }
    val answer by loaded(data) { data.repository.settings() }
    val today = rememberNow(data.clock).toLocalDate()
    val state = model.change.state
    val title = stringResource(setting.title)
    if (state.hasCheck) return CheckPage(
        model.change, false, today, After(onSchedule = {}, onClose = nav::back),
        onBack = { if (state.preview == null || state.work != Work.Idle) nav.back() else model.change.backToForm() },
    )
    Column(Modifier.fillMaxSize()) {
        PartTopBar(title, onBack = nav::back)
        val saved = answer.data
        val revision = saved?.revision
        if (saved == null || revision == null) {
            SecondLine(stringResource(if (answer.problem == null && saved == null) R.string.loading else R.string.areas_not_read), Modifier.padding(16.dp, 12.dp))
            return@Column
        }
        Column(Modifier.weight(1f).fillMaxWidth().verticalScroll(rememberScrollState()).padding(bottom = 24.dp)) {
            when (setting) {
                Setting.Language -> Languages(model, saved)
                Setting.Lunar -> Lunar(model, saved)
                Setting.Reminders -> Reminders(model, saved)
                Setting.Length -> Length(model, saved)
                Setting.Morning -> Morning(model, saved)
                Setting.Parts -> Parts(model, saved)
            }
            SecondLine(stringResource(R.string.settings_shared_note), Modifier.padding(16.dp, 12.dp))
            TroubleText(state, Modifier.padding(16.dp, 4.dp), stays = true)
            WorkText(model.change, Modifier.padding(horizontal = 16.dp))
        }
        BottomButton(stringResource(R.string.preview), state.work == Work.Idle && model.chosen.isNotEmpty()) { model.preview(revision, title) }
    }
}

private fun SettingModel.text(name: String, saved: String?) = if (name in chosen) chosen[name]!!.jsonPrimitive.contentOrNull else saved
private fun code(one: Enum<*>?) = one?.name?.lowercase()

@Composable
private fun Choice(model: SettingModel, name: String, saved: String?, options: List<Pair<String, String>>) =
    ChoiceRows(options.map { it.second }, options.indexOfFirst { it.first == model.text(name, saved) }, { model.choose(name, JsonPrimitive(options[it].first)) })

@Composable
private fun Languages(model: SettingModel, saved: SavedSettings) = Choice(
    model, "language", code(saved.language.takeIf { it != Language.Other }), listOf("en" to "English", "hi" to "हिन्दी", "hinglish" to "Hinglish"),
)

@Composable
private fun Lunar(model: SettingModel, saved: SavedSettings) {
    SectionTitle(stringResource(R.string.settings_month_names))
    Choice(
        model, "lunar_convention", code(saved.lunarConvention.takeIf { it != LunarConvention.Other }),
        listOf("purnimanta" to stringResource(R.string.settings_purnimanta), "amanta" to stringResource(R.string.settings_amanta)),
    )
    SectionTitle(stringResource(R.string.settings_intercalation))
    Choice(
        model, "intercalation", code(saved.intercalation.takeIf { it != Intercalation.Other }),
        listOf("ordinary" to stringResource(R.string.inter_ordinary), "adhika" to stringResource(R.string.inter_adhika), "both" to stringResource(R.string.inter_both)),
    )
    SectionTitle(stringResource(R.string.two_days))
    Choice(model, "two_days", saved.twoDays, TWO_DAYS.mapNotNull { (code, text) -> code?.let { it to stringResource(text) } })
}

@Composable
private fun Reminders(model: SettingModel, saved: SavedSettings) {
    val chosen = (model.chosen["reminders_before"] as? JsonArray)?.map { it.jsonPrimitive.int } ?: saved.remindersBefore.orEmpty()
    ReminderMarks(chosen) { list -> model.choose("reminders_before", JsonArray(list.sortedDescending().map(::JsonPrimitive))) }
}

/** `"none"` is the choice of no length; null in the settings is "not chosen". */
@Composable
private fun Length(model: SettingModel, saved: SavedSettings) {
    val words = words()
    val now = model.text("usual_minutes", saved.usualMinutes?.toString())
    val known = LENGTHS.map { it?.toString() ?: "none" } + listOfNotNull(now?.takeIf { text -> text != "none" && LENGTHS.none { "$it" == text } })
    fun choose(text: String) = model.choose("usual_minutes", text.toIntOrNull()?.let { JsonPrimitive(it) } ?: JsonPrimitive(text))
    ChoiceRows(known.map { it.toIntOrNull()?.let(words::duration) ?: stringResource(R.string.no_length) }, known.indexOf(now), { choose(known[it]) })
    OtherMinutes { if (it in 1..1440) choose("$it") }
}

@Composable
private fun Morning(model: SettingModel, saved: SavedSettings) {
    val time = model.text("morning_message", saved.morningMessage?.toString())?.let(LocalTime::parse)
    var opens by rememberSaveable { mutableStateOf(false) }
    fun choose(next: LocalTime?) = model.choose("morning_message", next?.let { JsonPrimitive("$it") } ?: JsonNull)
    SwitchRow(
        stringResource(R.string.settings_morning_on), stringResource(R.string.settings_morning_note), time != null,
        { choose(if (it) saved.morningMessage ?: LocalTime.of(6, 30) else null) },
    )
    if (time != null) PickRow(stringResource(R.string.pick_time), words().time(time), { opens = true })
    if (opens) TimeDialog(time, { opens = false }) { opens = false; choose(it) }
}

@Composable
private fun Parts(model: SettingModel, saved: SavedSettings) {
    val chosen = (model.chosen["parts"] as? JsonObject).orEmpty()
    @Composable
    fun line(name: String, title: Int, was: Boolean) = SwitchRow(
        stringResource(title), null, chosen[name]?.jsonPrimitive?.booleanOrNull ?: was, { model.choose("parts", JsonObject(chosen + (name to JsonPrimitive(it)))) },
    )
    line("routines", R.string.routines, saved.parts.routines)
    line("bills", R.string.bills, saved.parts.bills)
    SecondLine(stringResource(R.string.settings_parts_kept), Modifier.padding(16.dp, 4.dp))
}
