package app.dincharya.ui.components

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.drawBehind
import androidx.compose.ui.graphics.PathEffect
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import app.dincharya.R
import app.dincharya.ui.theme.extra
import java.time.LocalDate
import java.time.temporal.ChronoUnit

// ---- Learning

/**
 * One goal. Open: date, progress, minutes, and in [content] the next session and topic as [FactRow]. Folded: one line.
 * [action] is the place of Report, Recall and Quiz in M14, at the top.
 */
@Composable
fun GoalBlock(
    title: String,
    by: LocalDate?,
    done: Int,
    topics: Int,
    minutes: Int,
    modifier: Modifier = Modifier,
    folded: Boolean = false,
    note: String? = null,
    onClick: (() -> Unit)? = null,
    action: (@Composable () -> Unit)? = null,
    content: @Composable ColumnScope.() -> Unit = {},
) = Column(modifier.fillMaxWidth()) {
    val progress = if (topics == 0) stringResource(R.string.learning_no_topics) else pluralStringResource(R.plurals.topics_done, topics, done, topics)
    Column(
        Modifier.fillMaxWidth().then(if (onClick == null) Modifier else Modifier.clickable(onClick = onClick))
            .heightIn(min = 48.dp).padding(16.dp, 12.dp).semantics(mergeDescendants = true) { heading() },
    ) {
        AppText(title, style = MaterialTheme.typography.titleLarge)
        if (folded) SecondLine(listOfNotNull(progress, note).joinToString(" · "))
        else {
            if (by != null) SecondLine(stringResource(R.string.by_date, words().longDay(by)))
            if (topics > 0) StepBar(done, topics, Modifier.padding(top = 12.dp, bottom = 6.dp))
            Progress(progress, if (minutes == 0) stringResource(R.string.learning_no_time) else stringResource(R.string.reported, words().duration(minutes)))
            if (note != null) SecondLine(note)
        }
    }
    action?.invoke()
    if (!folded) content()
}

@Composable
private fun Progress(first: String, second: String) {
    val strong = MaterialTheme.typography.labelLarge
    if (largeText) Column { AppText(first, style = strong); SecondLine(second) }
    else Row { AppText(first, Modifier.weight(1f), strong); SecondLine(second) }
}

/** One piece for each topic. Silent: the number stands below it. */
@Composable
fun StepBar(done: Int, topics: Int, modifier: Modifier = Modifier) {
    val color = MaterialTheme.extra.learning
    // more pieces than a narrow screen can show become one line with the same share
    if (topics > 24) return Box(modifier.fillMaxWidth().height(8.dp).border(1.5.dp, color, CircleShape)) {
        Box(Modifier.fillMaxWidth(done / topics.toFloat()).height(8.dp).background(color, CircleShape))
    }
    Row(modifier.fillMaxWidth(), Arrangement.spacedBy(4.dp)) {
        repeat(topics) {
            Box(
                Modifier.weight(1f).height(8.dp)
                    .then(if (it < done) Modifier.background(color, CircleShape) else Modifier.border(1.5.dp, color, CircleShape)),
            )
        }
    }
}

enum class TopicState(internal val word: Int) {
    Pending(R.string.topic_pending), InProgress(R.string.topic_in_progress), Done(R.string.topic_done), Skipped(R.string.topic_skipped)
}

/** One topic of a goal. [score] is ready text, "quiz 8 of 10". */
@Composable
fun TopicRow(
    position: Int, title: String, state: TopicState, modifier: Modifier = Modifier, score: String? = null, reviseOn: LocalDate? = null,
) = Row(modifier.fillMaxWidth().padding(16.dp, 8.dp).semantics(mergeDescendants = true) {}) {
    Position(position, Modifier.alignByBaseline())
    Column(Modifier.weight(1f).alignByBaseline()) {
        AppText(title, style = MaterialTheme.typography.titleMedium)
        val revise = reviseOn?.let { stringResource(R.string.revise_on, words().shortDay(it)) }
        SecondLine(
            listOfNotNull(stringResource(state.word), score, revise).joinToString(" · "),
            color = if (state == TopicState.InProgress) MaterialTheme.extra.learning else MaterialTheme.colorScheme.onSurfaceVariant,
        )
    }
}

@Composable
private fun Position(number: Int, modifier: Modifier) = AppText(
    number.toString(), modifier.widthIn(min = 28.dp).padding(end = 8.dp),
    MaterialTheme.typography.bodyMedium.copy(fontWeight = FontWeight.Medium, lineHeight = MaterialTheme.typography.titleMedium.lineHeight),
    MaterialTheme.colorScheme.onSurfaceVariant,
)

// ---- Routines

enum class DayMark(internal val word: Int) {
    Marked(R.string.marked), NotMarked(R.string.not_marked), Planned(R.string.planned), Nothing(R.string.nothing_planned);

    companion object {
        /** From the `planned` and `marked` of the API. Today without a mark is still planned. */
        fun of(date: LocalDate, planned: Boolean, marked: Boolean, today: LocalDate) = when {
            marked -> Marked
            !planned -> Nothing
            date < today -> NotMarked
            else -> Planned
        }
    }
}

/**
 * One routine in one week: "3 of 5 days", the seven places, what is not marked, the minutes and your own steps.
 * No judgement. [action] is the place of Log in M13.
 */
@Composable
fun RoutineBlock(
    name: String,
    goalDays: Int,
    markedDays: Int,
    days: List<Pair<LocalDate, DayMark>>,
    minutes: Int,
    modifier: Modifier = Modifier,
    steps: List<String> = emptyList(),
    onClick: (() -> Unit)? = null,
    action: (@Composable () -> Unit)? = null,
) = Column(modifier.fillMaxWidth().padding(vertical = 4.dp)) {
    val words = words()
    Column(
        Modifier.fillMaxWidth().then(if (onClick == null) Modifier else Modifier.clickable(onClick = onClick))
            .heightIn(min = 48.dp).padding(16.dp, 8.dp).semantics(mergeDescendants = true) { heading() },
    ) {
        val title = @Composable { space: Modifier -> AppText(name, space, MaterialTheme.typography.titleLarge) }
        val count = @Composable {
            Row {
                AppText(markedDays.toString(), Modifier.alignByBaseline(), MaterialTheme.typography.headlineSmall)
                Spacer(Modifier.width(4.dp))
                SecondLine(pluralStringResource(R.plurals.of_days, goalDays, goalDays), Modifier.alignByBaseline())
            }
        }
        if (largeText) { title(Modifier); count() }
        else Row(verticalAlignment = Alignment.CenterVertically) { title(Modifier.weight(1f)); count() }
    }
    WeekMarks(days, Modifier.padding(16.dp, 2.dp, 16.dp, 8.dp))
    val open = days.filter { it.second == DayMark.NotMarked }.joinToString(", ") { words.shortWeekday(it.first) }
    val facts = listOfNotNull(
        if (open.isEmpty()) null else stringResource(R.string.not_marked_days, open),
        if (minutes == 0) null else stringResource(R.string.reported, words.duration(minutes)),
    )
    if (facts.isNotEmpty()) SecondLine(facts.joinToString(" · "), Modifier.padding(horizontal = 16.dp))
    action?.invoke()
    if (steps.isNotEmpty()) StepsList(steps, Modifier.padding(top = 12.dp))
}

/** Seven places from Monday. Each says its state in words. */
@Composable
fun WeekMarks(days: List<Pair<LocalDate, DayMark>>, modifier: Modifier = Modifier) = BoxWithConstraints(modifier.fillMaxWidth()) {
    val scale = weekdayScale(maxWidth / 7)
    Row(Modifier.fillMaxWidth()) {
        val words = words()
        for ((date, mark) in days) Column(
            Modifier.weight(1f).sentence(words.weekday(date), stringResource(mark.word)),
            horizontalAlignment = Alignment.CenterHorizontally,
        ) {
            TextAtMost(scale) {
                AppText(
                    words.shortWeekday(date), maxLines = 1, color = MaterialTheme.colorScheme.onSurfaceVariant,
                    style = weekdayStyle,
                )
            }
            Spacer(Modifier.height(2.dp))
            MarkSign(mark, 32)
        }
    }
}

/** A filled disc with a tick, a dashed ring, a ring, or nothing: shapes, not only colours. */
@Composable
private fun MarkSign(mark: DayMark, size: Int) {
    val color = MaterialTheme.extra.routines
    val edge = MaterialTheme.colorScheme.outline
    Box(
        Modifier.size(size.dp).then(
            when (mark) {
                DayMark.Marked -> Modifier.background(color, CircleShape)
                DayMark.Planned -> Modifier.border(1.5.dp, color, CircleShape)
                DayMark.NotMarked -> Modifier.drawBehind {
                    val line = 1.5.dp.toPx()
                    val dash = (if (size > 20) 4.5f else 3f).dp.toPx()
                    drawCircle(edge, this.size.minDimension / 2 - line / 2, style = Stroke(line, pathEffect = PathEffect.dashPathEffect(floatArrayOf(dash, dash))))
                }
                DayMark.Nothing -> Modifier
            },
        ),
        Alignment.Center,
    ) { if (mark == DayMark.Marked) AppIcon(R.drawable.check, size = size * 9 / 16, tint = MaterialTheme.colorScheme.surface) }
}

/** What the signs of [WeekMarks] mean. */
@OptIn(ExperimentalLayoutApi::class)
@Composable
fun MarksKey(modifier: Modifier = Modifier) = FlowRow(modifier.fillMaxWidth().padding(16.dp, 8.dp), Arrangement.spacedBy(16.dp)) {
    for (mark in listOf(DayMark.Marked, DayMark.NotMarked, DayMark.Planned)) Row(verticalAlignment = Alignment.CenterVertically) {
        MarkSign(mark, 16)
        Spacer(Modifier.width(6.dp))
        AppText(stringResource(mark.word), style = MaterialTheme.typography.labelMedium.copy(fontWeight = FontWeight.Normal), color = MaterialTheme.colorScheme.onSurfaceVariant)
    }
}

/** The steps the owner wrote for a routine. */
@Composable
fun StepsList(steps: List<String>, modifier: Modifier = Modifier) = Column(modifier.fillMaxWidth().padding(horizontal = 16.dp)) {
    AppText(
        stringResource(R.string.your_steps), Modifier.semantics { heading() },
        MaterialTheme.typography.bodyMedium.copy(fontWeight = FontWeight.Medium), MaterialTheme.colorScheme.onSurfaceVariant,
    )
    steps.forEachIndexed { index, step ->
        Row(Modifier.padding(vertical = 1.dp).semantics(mergeDescendants = true) {}) {
            AppText("${index + 1}.", Modifier.widthIn(min = 24.dp).padding(end = 6.dp))
            AppText(step)
        }
    }
}

// ---- Bills

/** One due date. Open bills carry the colour of the part in their words, never red. [action] is the place of Pay in M15. */
@Composable
fun DueRow(name: String, due: LocalDate, today: LocalDate, modifier: Modifier = Modifier, action: (@Composable () -> Unit)? = null) =
    Row(modifier.fillMaxWidth().padding(16.dp, 8.dp), verticalAlignment = Alignment.CenterVertically) {
        val words = words()
        val days = ChronoUnit.DAYS.between(today, due).toInt()
        val state = when {
            days < 0 -> pluralStringResource(R.plurals.was_due, -days, -days)
            days == 0 -> stringResource(R.string.due_today)
            days == 1 -> stringResource(R.string.due_tomorrow)
            else -> stringResource(R.string.due_in, days)
        }
        val color = if (days <= 0) MaterialTheme.extra.bills else androidx.compose.ui.graphics.Color.Unspecified
        Row(Modifier.weight(1f).sentence(name, words.day(due), state), verticalAlignment = Alignment.CenterVertically) {
            Column(Modifier.widthIn(min = 48.dp), horizontalAlignment = Alignment.CenterHorizontally) {
                AppText(due.dayOfMonth.toString(), style = MaterialTheme.typography.headlineSmall.copy(lineHeight = MaterialTheme.typography.titleLarge.lineHeight), color = color)
                AppText(words.monthOnly(due), style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
            Spacer(Modifier.width(16.dp))
            Column(Modifier.weight(1f)) {
                AppText(name, style = MaterialTheme.typography.titleMedium)
                AppText(
                    state, color = if (days <= 0) color else MaterialTheme.colorScheme.onSurfaceVariant,
                    style = MaterialTheme.typography.bodyMedium.copy(fontWeight = if (days <= 0) FontWeight.Medium else FontWeight.Normal),
                )
            }
        }
        action?.invoke()
    }

/** What was paid for one bill in a year. */
@Composable
fun PaidRow(name: String, payments: Int, paise: Long, hidden: Boolean, modifier: Modifier = Modifier) {
    val count = pluralStringResource(R.plurals.paid, payments, payments)
    val frame = modifier.fillMaxWidth().padding(16.dp, 6.dp)
    if (largeText) Column(frame) { TitleAndLines(name, listOf(count)); Amount(paise, hidden) }
    else Row(frame, verticalAlignment = Alignment.CenterVertically) {
        TitleAndLines(name, listOf(count), Modifier.weight(1f).semantics(mergeDescendants = true) {})
        Amount(paise, hidden)
    }
}

/** ₹ with Indian grouping. Hidden: a tap shows this one until the screen is left. */
@Composable
fun Amount(paise: Long, hidden: Boolean, modifier: Modifier = Modifier) {
    var shown by remember(hidden) { mutableStateOf(!hidden) }
    val style = MaterialTheme.typography.bodyLarge.copy(fontWeight = FontWeight.SemiBold)
    if (shown) AppText(words().rupees(paise), modifier, style)
    else {
        val label = stringResource(R.string.amount_hidden)
        Box(
            modifier.clickable(onClickLabel = stringResource(R.string.show)) { shown = true }
                .heightIn(min = 48.dp).semantics(mergeDescendants = true) { contentDescription = label },
            Alignment.CenterEnd,
        ) { AppText(HIDDEN, Modifier.clearAndSetSemantics {}, style, MaterialTheme.colorScheme.onSurfaceVariant, TextAlign.End) }
    }
}

internal const val HIDDEN = "₹ ••••"

/** "Paid in 2027" with one arrow to the year before and one back. */
@Composable
fun YearRow(text: String, onBefore: (() -> Unit)?, onAfter: (() -> Unit)?, modifier: Modifier = Modifier) =
    Row(modifier.fillMaxWidth().padding(end = 4.dp), verticalAlignment = Alignment.CenterVertically) {
        AppText(
            text, Modifier.weight(1f).padding(16.dp, 14.dp).semantics { heading() },
            MaterialTheme.typography.labelLarge, MaterialTheme.colorScheme.onSurfaceVariant,
        )
        Arrows(stringResource(R.string.year_before), onBefore, stringResource(R.string.year_after), onAfter)
    }

// ---- Reflection

/** Two counts of the last seven days, nothing more. */
@Composable
fun CountPair(written: Int, skipped: Int, modifier: Modifier = Modifier) = Row(
    modifier.fillMaxWidth().padding(horizontal = 16.dp), Arrangement.spacedBy(40.dp),
) {
    for ((count, word) in listOf(written to R.string.written, skipped to R.string.not_today))
        Column(Modifier.semantics(mergeDescendants = true) {}) {
            AppText(count.toString(), style = MaterialTheme.typography.headlineLarge)
            SecondLine(stringResource(word))
        }
}

@Composable
fun QuestionRow(number: Int, text: String, modifier: Modifier = Modifier) =
    Row(modifier.fillMaxWidth().padding(16.dp, 8.dp).semantics(mergeDescendants = true) {}) {
        Position(number, Modifier.alignByBaseline())
        AppText(text, Modifier.alignByBaseline(), MaterialTheme.typography.titleMedium)
    }
