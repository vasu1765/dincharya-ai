package app.dincharya.ui.components

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyListState
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.IconButton
import androidx.compose.material3.IconButtonDefaults
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.SuggestionChip
import androidx.compose.material3.SuggestionChipDefaults
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardCapitalization
import androidx.compose.ui.unit.dp
import app.dincharya.R
import app.dincharya.ui.Language
import app.dincharya.ui.inVoice
import java.time.LocalDate
import java.time.LocalDateTime
import kotlinx.coroutines.delay

/**
 * The kinds of answer. A new kind is one more class here and one more branch in [AnswerItem].
 */
sealed interface AnswerBlock

/** The bot's own text in the language the bot gave it. */
data class TextBlock(val text: String, val language: Language) : AnswerBlock

/** A word that opens a screen; [route] as the API sends it. */
data class LinkBlock(val label: String, val route: String) : AnswerBlock

/** A wish to change something: the sentence exactly as typed, for Telegram. */
data class CopyBlock(val sentence: String) : AnswerBlock

/** The bot needs to know which one is meant. Each choice sends its [Choice.question]. */
data class ChoicesBlock(val choices: List<Choice>) : AnswerBlock
data class Choice(val label: String, val question: String)

/** The check of a change, with its own buttons: ui/change/Check.kt. */
class ChangeBlock(val content: @Composable () -> Unit) : AnswerBlock

/** A kind that this version of the app does not know. */
data object UnknownBlock : AnswerBlock

/** One question and its answer. Null [answer]: it is not there yet. */
data class Exchange(val id: String, val asked: LocalDateTime, val question: String, val answer: List<AnswerBlock>?)

/** What the blocks of an answer can start. */
class AnswerActions(val onLink: (String) -> Unit, val onQuestion: (String) -> Unit)

/**
 * The Assistant: the conversation from top to bottom, and the [field] below it. A new answer is placed so that its
 * question is at the top. [empty] stands in the middle before the first question, usually [ExampleChips].
 */
@Composable
fun Conversation(
    exchanges: List<Exchange>,
    today: LocalDate,
    hideAmounts: Boolean,
    actions: AnswerActions,
    onRetry: (Exchange) -> Unit,
    modifier: Modifier = Modifier,
    list: LazyListState = rememberLazyListState(),
    empty: @Composable () -> Unit = {},
    field: @Composable () -> Unit,
) = Column(modifier.fillMaxSize()) {
    val last = exchanges.lastOrNull()
    LaunchedEffect(last?.id, last?.answer == null) { if (exchanges.isNotEmpty()) list.scrollToItem(exchanges.lastIndex) }
    LazyColumn(Modifier.weight(1f).fillMaxWidth(), list, contentPadding = PaddingValues(bottom = 20.dp)) {
        if (exchanges.isEmpty()) item { empty() }
        itemsIndexed(exchanges, { _, it -> it.id }) { index, it ->
            QuestionItem(it.question, it.asked, today)
            if (it.answer == null) NoAnswerYet(it.id) { onRetry(it) }
            else AnswerItem(it.answer, hideAmounts, actions, announce = index == exchanges.lastIndex)
        }
    }
    field()
}

@Composable
fun QuestionItem(text: String, asked: LocalDateTime, today: LocalDate, modifier: Modifier = Modifier) =
    Box(modifier.fillMaxWidth().padding(start = 16.dp, top = 16.dp, end = 16.dp), Alignment.CenterEnd) {
        val time = words().moment(asked, today)
        Surface(
            Modifier.widthIn(max = 296.dp).sentence(stringResource(R.string.you_asked, time) + ": " + text),
            MaterialTheme.shapes.medium, MaterialTheme.colorScheme.surfaceContainer, MaterialTheme.colorScheme.onSurface,
        ) {
            Column(Modifier.padding(14.dp, 8.dp)) {
                AppText(text, style = MaterialTheme.typography.titleMedium)
                AppText(time, style = MaterialTheme.typography.labelMedium.copy(fontWeight = FontWeight.Normal), color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
        }
    }

/** A list of blocks as plain text on the ground. TalkBack says a new answer once. */
@Composable
fun AnswerItem(
    blocks: List<AnswerBlock>, hideAmounts: Boolean, actions: AnswerActions, modifier: Modifier = Modifier, announce: Boolean = false,
) = Column(
    modifier.fillMaxWidth().padding(start = 16.dp, top = 10.dp, end = 16.dp)
        .then(if (announce) Modifier.semantics { liveRegion = LiveRegionMode.Polite } else Modifier),
) {
    for (block in blocks) when (block) {
        is TextBlock -> AnswerText(block, hideAmounts)
        is LinkBlock -> Box(
            Modifier.clickable { actions.onLink(block.route) }.heightIn(min = 48.dp), Alignment.CenterStart,
        ) { LinkWords(block.label) }
        is CopyBlock -> {
            AppText(stringResource(R.string.only_in_telegram))
            CopyCommand(block.sentence, Modifier.padding(top = 10.dp))
        }
        is ChoicesBlock -> Chips(block.choices.map { it.label }, Modifier.padding(top = 8.dp)) { actions.onQuestion(block.choices[it].question) }
        is ChangeBlock -> block.content()
        UnknownBlock -> AppText(stringResource(R.string.update_app), color = MaterialTheme.colorScheme.onSurfaceVariant)
    }
}

private const val FIRST_LINES = 12
internal val AMOUNT = Regex("₹\\s?[0-9][0-9,]*(\\.[0-9]+)?")

/** The first 12 lines, then "Show all 24 lines". Hidden amounts show after a tap, as on the screen of the bills. */
@Composable
private fun AnswerText(block: TextBlock, hideAmounts: Boolean) {
    var all by rememberSaveable(block.text) { mutableStateOf(false) }
    var revealed by remember(hideAmounts) { mutableStateOf(false) }
    val lines = block.text.lines()
    val hide = hideAmounts && !revealed && AMOUNT.containsMatchIn(block.text)
    val text = (if (all || lines.size <= FIRST_LINES) lines else lines.take(FIRST_LINES)).joinToString("\n")
    Text(
        (if (hide) AMOUNT.replace(text, HIDDEN) else text).inVoice(block.language),
        if (hide) Modifier.clickable(onClickLabel = stringResource(R.string.show)) { revealed = true }.heightIn(min = 48.dp) else Modifier,
    )
    if (!all && lines.size > FIRST_LINES) TextButton({ all = true }, Modifier.heightIn(min = 48.dp), contentPadding = PaddingValues(0.dp)) {
        AppText(pluralStringResource(R.plurals.show_lines, lines.size, lines.size), style = MaterialTheme.typography.labelLarge)
    }
}

/** A thin line after 300 ms; after 10 s "No answer yet." Asking again is harmless: it only reads. */
@Composable
private fun NoAnswerYet(id: String, onRetry: () -> Unit) {
    var asked by remember(id) { mutableStateOf(1) }
    var stage by remember(id) { mutableStateOf(0) }
    LaunchedEffect(id, asked) { stage = 0; delay(300); stage = 1; delay(9_700); stage = 2 }
    Column(Modifier.fillMaxWidth().padding(top = 10.dp)) {
        if (stage == 1) ProgressLine()
        if (stage == 2) ErrorLine(stringResource(R.string.no_answer_yet), { asked++; onRetry() })
    }
}

/**
 * The field above the bar. Send is always there, and off while the field is empty; Enter makes a new line; at most 1,000 characters.
 * With [onRetry] the question could not be sent: it stays, and it is never sent later by itself.
 * The voice button of M18 takes the place of Send while the field is empty.
 */
@Composable
fun AskField(text: String, onText: (String) -> Unit, onSend: () -> Unit, modifier: Modifier = Modifier, onRetry: (() -> Unit)? = null) =
    Column(modifier.fillMaxWidth().padding(start = 16.dp, top = 8.dp, end = 16.dp, bottom = 12.dp)) {
        if (onRetry != null) SecondLine(
            stringResource(R.string.question_kept), Modifier.padding(bottom = 8.dp).semantics { liveRegion = LiveRegionMode.Polite },
        )
        val label = stringResource(R.string.ask_hint)
        OutlinedTextField(
            value = text,
            onValueChange = { onText(it.take(MAX_QUESTION)) },
            modifier = Modifier.fillMaxWidth().semantics { contentDescription = label },
            textStyle = MaterialTheme.typography.bodyLarge,
            placeholder = { AppText(label) },
            trailingIcon = when {
                onRetry != null -> ({
                    TextButton(onRetry, Modifier.heightIn(min = 48.dp)) {
                        AppText(stringResource(R.string.try_again), style = MaterialTheme.typography.labelLarge)
                    }
                })
                else -> ({
                    IconButton(
                        onSend, Modifier.size(48.dp), enabled = text.isNotBlank(),
                        colors = IconButtonDefaults.iconButtonColors(
                            contentColor = MaterialTheme.colorScheme.primary, disabledContentColor = MaterialTheme.colorScheme.outline,
                        ),
                    ) { AppIcon(R.drawable.send, stringResource(R.string.send)) }
                })
            },
            keyboardOptions = KeyboardOptions(KeyboardCapitalization.Sentences),
            maxLines = 6,
            shape = MaterialTheme.shapes.medium,
        )
    }

private const val MAX_QUESTION = 1_000

/** Questions that work. A tap sends one. Give only those of parts that are on. */
@Composable
fun ExampleChips(examples: List<String>, onExample: (String) -> Unit, modifier: Modifier = Modifier) = Column(modifier.fillMaxWidth()) {
    SectionTitle(stringResource(R.string.for_example))
    Chips(examples, Modifier.padding(16.dp, 4.dp)) { onExample(examples[it]) }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun Chips(labels: List<String>, modifier: Modifier, onClick: (Int) -> Unit) =
    FlowRow(modifier.fillMaxWidth(), Arrangement.spacedBy(8.dp), Arrangement.spacedBy(8.dp)) {
        labels.forEachIndexed { index, label ->
            SuggestionChip(
                onClick = { onClick(index) },
                label = { AppText(label, Modifier.padding(vertical = 4.dp), MaterialTheme.typography.titleMedium) },
                modifier = Modifier.heightIn(min = 48.dp),
                shape = MaterialTheme.shapes.medium,
                colors = SuggestionChipDefaults.suggestionChipColors(labelColor = MaterialTheme.colorScheme.onSurface),
                border = androidx.compose.foundation.BorderStroke(1.dp, MaterialTheme.colorScheme.outline),
            )
        }
    }
