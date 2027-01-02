package app.dincharya.ui.assistant

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import androidx.lifecycle.ViewModel
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.viewModelScope
import androidx.lifecycle.viewmodel.compose.viewModel
import app.dincharya.R
import app.dincharya.core.now
import app.dincharya.data.AppData
import app.dincharya.data.Exchange as Answered
import app.dincharya.data.Problem
import app.dincharya.data.Reply
import app.dincharya.data.ReplyKind
import app.dincharya.data.Repository
import app.dincharya.ui.Language
import app.dincharya.ui.LocalLanguage
import app.dincharya.ui.Navigator
import app.dincharya.ui.Routes
import app.dincharya.ui.components.AnswerActions
import app.dincharya.ui.components.AnswerBlock
import app.dincharya.ui.components.AppText
import app.dincharya.ui.components.AskField
import app.dincharya.ui.components.Choice
import app.dincharya.ui.components.ChoicesBlock
import app.dincharya.ui.components.ConnectionButton
import app.dincharya.ui.components.Conversation
import app.dincharya.ui.components.CopyBlock
import app.dincharya.ui.components.DataStatus
import app.dincharya.ui.components.ErrorLine
import app.dincharya.ui.components.ExampleChips
import app.dincharya.ui.components.Exchange
import app.dincharya.ui.components.Link
import app.dincharya.ui.components.LinkBlock
import app.dincharya.ui.components.Part
import app.dincharya.ui.components.PartTopBar
import app.dincharya.ui.components.Screen
import app.dincharya.ui.components.ScreenState
import app.dincharya.ui.components.TextBlock
import app.dincharya.ui.components.UnknownBlock
import app.dincharya.ui.components.rememberNow
import app.dincharya.ui.components.roomBesideTitle
import app.dincharya.ui.components.words
import app.dincharya.ui.inIndia
import app.dincharya.ui.loaded
import app.dincharya.ui.needsToken
import java.time.Clock
import java.time.LocalDate
import java.time.LocalDateTime
import java.time.YearMonth
import kotlinx.coroutines.Job
import kotlinx.coroutines.launch

/** What is typed and what is on its way. It lives as long as the entry of the bar, also while another screen is open. */
internal class AssistantModel(private val repository: Repository, private val clock: Clock, text: String?) : ViewModel() {
    class Question(val id: String, val text: String, val asked: LocalDateTime) { internal var job: Job? = null }

    var field by mutableStateOf(text.orEmpty())
    val waiting = mutableStateListOf<Question>()
    var problem by mutableStateOf<Problem?>(null)
        private set
    private var number = 0

    fun send(text: String) {
        val question = Question("waiting ${++number}", text.trim(), clock.now().inIndia())
        if (question.text.isEmpty()) return
        problem = null
        waiting += question
        question.job = viewModelScope.launch {
            val trouble = repository.ask(question.text).problem
            waiting -= question
            if (trouble != null) {                                       // back into the field, and never sent again by itself
                field = listOf(question.text, field).filter { it.isNotBlank() }.joinToString("\n")
                problem = trouble
            }
        }
    }

    fun sendField() { val text = field; field = ""; send(text) }

    fun again(id: String) {
        val question = waiting.find { it.id == id } ?: return
        question.job?.cancel()
        waiting -= question
        send(question.text)
    }
}

/** Ask in one's own words. The laptop answers with the rules of the bot; nothing can be changed here. [text] only fills the field. */
@Composable
fun AssistantScreen(data: AppData, nav: Navigator, text: String?) {
    val model = viewModel { AssistantModel(data.repository, data.clock, text) }
    val today = rememberNow(data.clock).toLocalDate()
    val answered by data.repository.conversation.collectAsStateWithLifecycle()
    val connection by data.connections.state.collectAsStateWithLifecycle()
    val lastSaved by data.connections.lastSaved.collectAsStateWithLifecycle()
    val showAmounts by data.choices.showAmounts.collectAsStateWithLifecycle()
    val settings by loaded(data) { data.repository.settings() }
    val parts = settings.data?.parts
    val routine = if (parts?.routines == true) loaded(data) { data.repository.today() }.value.data?.routines?.items?.firstOrNull()?.name else null
    var examplesOpen by rememberSaveable { mutableStateOf(false) }

    val examples = listOfNotNull(
        stringResource(R.string.ask_today), stringResource(R.string.ask_yesterday), stringResource(R.string.ask_tithi), stringResource(R.string.ask_festivals),
        routine?.let { stringResource(R.string.ask_routine, it) }, if (parts?.bills == true) stringResource(R.string.ask_bills) else null,
    )
    val talk = answered.map { Exchange("${it.id}", it.at.inIndia(), it.question, blocks(it.reply, examples)) } +
        model.waiting.map { Exchange(it.id, it.asked, it.text, null) }
    val noToken = connection?.hasToken == false || settings.problem.needsToken || model.problem.needsToken
    val offline = settings.problem == Problem.NotReachable || model.problem == Problem.NotReachable
    val status = DataStatus(offlineAsOf = if (offline) (lastSaved ?: settings.asOf)?.inIndia() else null)
    fun ask(question: String) { examplesOpen = false; model.send(question) }

    BackHandler(examplesOpen) { examplesOpen = false }
    Screen(
        header = {
            val beside = roomBesideTitle
            val link = @Composable {
                if (!noToken) ConnectionButton(
                    if (offline) Link.Offline else Link.of(settings), settings.asOf?.inIndia(), today, { nav.open(Routes.SETTINGS) }, wide = !beside,
                )
            }
            Column {
                PartTopBar(stringResource(R.string.assistant)) {
                    if (talk.isNotEmpty() && !noToken) TextButton({ examplesOpen = !examplesOpen }, Modifier.heightIn(min = 48.dp)) {
                        AppText(stringResource(R.string.examples), style = MaterialTheme.typography.labelLarge)
                    }
                    if (beside) link()
                }
                if (!beside) link()
            }
        },
        state = if (noToken) ScreenState.NoToken else ScreenState.Ready(Unit, status),
        today = today, onRefresh = data.repository::refresh, onConnect = { nav.open(Routes.CONNECTION) },
    ) {
        Conversation(
            if (examplesOpen) emptyList() else talk, today, !showAmounts, AnswerActions({ nav.open(it) }, ::ask), { model.again(it.id) },
            empty = {
                AppText(stringResource(R.string.ask_intro), Modifier.padding(16.dp, 10.dp))
                ExampleChips(examples, ::ask)
            },
        ) {
            val other = when (model.problem) {
                null, Problem.NotReachable -> null
                Problem.CalendarAway -> R.string.question_kept_calendar
                else -> R.string.question_kept_error
            }
            Column {
                if (other != null && model.field.isNotBlank()) ErrorLine(stringResource(other), model::sendField)
                AskField(
                    model.field, { model.field = it }, model::sendField,
                    onRetry = if (model.problem == Problem.NotReachable && model.field.isNotBlank()) model::sendField else null,
                )
            }
        }
    }
}

/** One answer of the laptop as the kinds of block that the conversation can show. */
@Composable
private fun blocks(reply: Reply, examples: List<String>): List<AnswerBlock> {
    val text = TextBlock(reply.text, Language.of(reply.language) ?: LocalLanguage.current)
    return when (reply.kind) {
        ReplyKind.Answer -> listOfNotNull(text, reply.link?.let { route -> linkWords(route)?.let { LinkBlock(it, route) } })
        ReplyKind.Change -> listOf(CopyBlock(reply.text))
        ReplyKind.Question -> listOf(text, ChoicesBlock(reply.options.map { Choice(it.label, it.text) }))
        ReplyKind.Unknown -> listOf(text, ChoicesBlock(examples.take(3).map { Choice(it, it) }))
        ReplyKind.Other -> listOf(UnknownBlock)
    }
}

/** What the link under an answer says. Null for an address that this version does not know. */
@Composable
private fun linkWords(route: String): String? {
    if (!Routes.isKnown(route)) return null
    val words = words()
    val last = route.substringAfterLast('/')
    val name = when {
        route.startsWith("calendar/day/") -> words.day(LocalDate.parse(last))
        route.startsWith("calendar/week/") -> return stringResource(R.string.open_week_of, words.shortDay(LocalDate.parse(last)))
        route.startsWith("calendar/month/") -> words.month(YearMonth.parse(last))
        route == Routes.SCHEDULES -> stringResource(R.string.all_schedules)
        route.startsWith("schedule/") -> return stringResource(R.string.open_schedule)
        route.startsWith("area/") -> stringResource((Part.entries.find { route.startsWith(it.route) } ?: return null).title)
        route.startsWith(Routes.SETTINGS) -> stringResource(R.string.settings)
        route == Routes.CALENDAR -> stringResource(R.string.calendar)
        route == Routes.TODAY -> stringResource(R.string.today)
        route == Routes.AREAS -> stringResource(R.string.areas)
        else -> return null
    }
    return stringResource(R.string.open_named, name)
}
