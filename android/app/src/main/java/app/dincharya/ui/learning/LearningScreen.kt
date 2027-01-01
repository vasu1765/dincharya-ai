package app.dincharya.ui.learning

import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.remember
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import app.dincharya.R
import app.dincharya.data.AppData
import app.dincharya.data.Goal
import app.dincharya.data.GoalState
import app.dincharya.data.LearningGoal
import app.dincharya.data.PlanState
import app.dincharya.data.Repository
import app.dincharya.data.Topic
import app.dincharya.data.TopicState
import app.dincharya.ui.Navigator
import app.dincharya.ui.Routes
import app.dincharya.ui.areas.Scrolling
import app.dincharya.ui.components.EmptyText
import app.dincharya.ui.components.FactRow
import app.dincharya.ui.components.GoalBlock
import app.dincharya.ui.components.LinkRow
import app.dincharya.ui.components.Part
import app.dincharya.ui.components.PartOff
import app.dincharya.ui.components.PartTopBar
import app.dincharya.ui.components.RowDivider
import app.dincharya.ui.components.ScheduleRow
import app.dincharya.ui.components.Screen
import app.dincharya.ui.components.SectionTitle
import app.dincharya.ui.components.TopicRow
import app.dincharya.ui.components.Words
import app.dincharya.ui.components.rememberNow
import app.dincharya.ui.components.words
import app.dincharya.ui.inIndia
import app.dincharya.ui.loaded
import app.dincharya.ui.screenState
import java.time.LocalDate
import java.time.LocalDateTime
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.combine

/** What is due for revision, one goal open and the others folded. */
@Composable
fun LearningScreen(data: AppData, nav: Navigator) {
    val answer by loaded(data) { data.repository.learning() }
    val now = rememberNow(data.clock)
    val goals = answer.data?.goals.orEmpty()
    val open = goals.find { it.state != GoalState.Completed }
    // the list has only numbers; the names of the topics are in the answer of each goal
    val wanted = goals.filter { it.revisionDue > 0 || it == open }.map { it.id }
    val details by key(data, wanted) { remember { data.repository.goalsOf(wanted) }.collectAsStateWithLifecycle(emptyMap()) }
    Screen(
        { PartTopBar(stringResource(R.string.learning), part = Part.Learning, off = answer.data?.enabled == false, onBack = nav::back) },
        answer.screenState(), now.toLocalDate(), data.repository::refresh, { nav.open(Routes.CONNECTION) },
    ) { learning ->
        Scrolling {
            if (!learning.enabled) PartOff(Part.Learning)
            else if (learning.goals.isEmpty()) EmptyText(stringResource(R.string.learning_empty), example = "/learn Linear algebra")
            else {
                Revision(goals, details, now.toLocalDate()) { nav.open(Routes.goal(it)) }
                if (open != null) {
                    OpenGoal(open, now) { nav.open(Routes.goal(open.id)) }
                    for (topic in details[open.id]?.items.orEmpty().around(5)) OneTopic(topic)
                    if (open.topics > 0) LinkRow(pluralStringResource(R.plurals.learning_all_topics, open.topics, open.topics), { nav.open(Routes.goal(open.id)) })
                }
                for (goal in goals) if (goal != open) {
                    RowDivider()
                    val note = when {
                        goal.state == GoalState.Completed -> stringResource(R.string.learning_completed)
                        goal.planState == PlanState.Paused -> stringResource(R.string.learning_plan_paused)
                        else -> null
                    }
                    GoalBlock(
                        goal.title, goal.targetDate, goal.topicsDone, goal.topics, goal.minutes,
                        folded = true, note = note, onClick = { nav.open(Routes.goal(goal.id)) },
                    )
                }
            }
        }
    }
}

@Composable
private fun Revision(goals: List<Goal>, details: Map<String, LearningGoal>, today: LocalDate, onGoal: (String) -> Unit) {
    val due = goals.filter { it.revisionDue > 0 }
    if (due.isEmpty()) return
    val words = words()
    SectionTitle(stringResource(R.string.learning_due))
    for (goal in due) {
        val topics = details[goal.id]?.items.orEmpty().filter { it.reviseOn != null && it.reviseOn <= today }
        for (topic in topics) {
            val day = topic.reviseOn ?: continue
            val since = if (day == today) words.relative(day, today) else stringResource(R.string.since, words.shortDay(day))
            ScheduleRow(topic.title, listOf("${goal.title} · $since"), { onGoal(goal.id) })
        }
        if (topics.isEmpty()) ScheduleRow(
            goal.title, listOf(pluralStringResource(R.plurals.areas_revision_due, goal.revisionDue, goal.revisionDue)), { onGoal(goal.id) },
        )
    }
    RowDivider()
}

/** A goal with its next session and topic. */
@Composable
internal fun OpenGoal(goal: Goal, now: LocalDateTime, onClick: (() -> Unit)? = null) {
    val completed = goal.state == GoalState.Completed
    GoalBlock(
        goal.title, goal.targetDate, goal.topicsDone, goal.topics, goal.minutes,
        note = if (completed) stringResource(R.string.learning_completed) else null, onClick = onClick,
    ) {
        val next = goal.nextSession?.inIndia()
        if (!completed) FactRow(
            stringResource(R.string.learning_next_session),
            when {
                goal.planState == PlanState.Paused -> stringResource(R.string.learning_plan_paused)
                next == null -> stringResource(R.string.learning_none_planned)
                next.toLocalDate() < now.toLocalDate() -> stringResource(R.string.not_available)      // out of a saved answer
                else -> words().dayAndTime(next, now.toLocalDate())
            },
        )
        if (goal.nextTopic != null) FactRow(stringResource(R.string.learning_next_topic), goal.nextTopic)
    }
}

/** Today, 7:00 PM */
internal fun Words.dayAndTime(at: LocalDateTime, today: LocalDate) =
    "${relative(at.toLocalDate(), today)}, ${time(at)}".replaceFirstChar(Char::titlecase)

@Composable
internal fun OneTopic(topic: Topic) = TopicRow(
    topic.position, topic.title,
    when (topic.state) {
        TopicState.Done -> app.dincharya.ui.components.TopicState.Done
        TopicState.InProgress -> app.dincharya.ui.components.TopicState.InProgress
        TopicState.Skipped -> app.dincharya.ui.components.TopicState.Skipped
        TopicState.Pending, TopicState.Other -> app.dincharya.ui.components.TopicState.Pending
    },
    score = quiz(topic.score, topic.outOf), reviseOn = topic.reviseOn,
)

/** quiz 8 of 10 */
@Composable
internal fun quiz(score: Int?, outOf: Int?): String? =
    if (score == null || outOf == null) null else stringResource(R.string.learning_quiz, score, outOf)

/** At most [size] topics in a row, with the first unfinished one and up to three before it. */
internal fun List<Topic>.around(size: Int): List<Topic> {
    val next = indexOfFirst { it.state != TopicState.Done && it.state != TopicState.Skipped }
    val first = (next - 3).coerceIn(0, (this.size - size).coerceAtLeast(0))
    return drop(first).take(size)
}

private fun Repository.goalsOf(ids: List<String>): Flow<Map<String, LearningGoal>> =
    combine(ids.map { learningGoal(it) }) { answers -> answers.mapNotNull { it.data }.filter { it.goal != null }.associateBy { it.goal!!.id } }
