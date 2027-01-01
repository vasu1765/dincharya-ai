package app.dincharya.ui.learning

import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalUriHandler
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import app.dincharya.R
import app.dincharya.data.AppData
import app.dincharya.data.LearningGoal
import app.dincharya.data.Problem
import app.dincharya.data.Resource
import app.dincharya.data.StudyReport
import app.dincharya.data.StudyResult
import app.dincharya.ui.Navigator
import app.dincharya.ui.Routes
import app.dincharya.ui.areas.Gone
import app.dincharya.ui.areas.Scrolling
import app.dincharya.ui.components.Part
import app.dincharya.ui.components.PartOff
import app.dincharya.ui.components.PartTopBar
import app.dincharya.ui.components.ScheduleRow
import app.dincharya.ui.components.Screen
import app.dincharya.ui.components.ScreenState
import app.dincharya.ui.components.SectionTitle
import app.dincharya.ui.components.TelegramHint
import app.dincharya.ui.components.TitleAndLines
import app.dincharya.ui.components.rememberNow
import app.dincharya.ui.components.words
import app.dincharya.ui.loaded
import app.dincharya.ui.screenState
import java.time.LocalDate

/** One goal: all topics, references and the latest reports. */
@Composable
fun GoalScreen(data: AppData, nav: Navigator, id: String) {
    val answer by loaded(data, id) { data.repository.learningGoal(id) }
    val now = rememberNow(data.clock)
    val state: ScreenState<LearningGoal?> = if (answer.problem == Problem.NotFound) ScreenState.Ready(null) else answer.screenState()
    Screen(
        { PartTopBar(stringResource(R.string.learning), part = Part.Learning, off = answer.data?.enabled == false, onBack = nav::back) },
        state, now.toLocalDate(), data.repository::refresh, { nav.open(Routes.CONNECTION) },
    ) { shown ->
        val goal = shown?.goal
        if (shown?.enabled == false) Scrolling { PartOff(Part.Learning) }
        else if (shown == null || goal == null) Gone(stringResource(R.string.learning_gone), stringResource(R.string.learning_all_goals), nav::back)
        else Scrolling {
            OpenGoal(goal, now)
            if (shown.items.isNotEmpty()) SectionTitle(stringResource(R.string.learning_topics))
            for (topic in shown.items) OneTopic(topic)
            if (shown.resources.isNotEmpty()) SectionTitle(stringResource(R.string.learning_references))
            for (resource in shown.resources) Reference(resource, shown.items.find { it.id == resource.topicId }?.title)
            if (shown.reports.isNotEmpty()) SectionTitle(stringResource(R.string.learning_reports))
            for (report in shown.reports) Report(report, now.toLocalDate())
            if (goal.nextTopic != null) TelegramHint(stringResource(R.string.learning_hint), command = "/done ${goal.nextTopic} 20 min")
        }
    }
}

@Composable
private fun Reference(resource: Resource, topic: String?) {
    val browser = LocalUriHandler.current
    val kind = when (resource.kind) {
        "link" -> R.string.learning_kind_link
        "book" -> R.string.learning_kind_book
        "note" -> R.string.learning_kind_note
        "video" -> R.string.learning_kind_video
        else -> R.string.learning_kind_other
    }
    val lines = listOfNotNull(listOfNotNull(stringResource(kind), topic).joinToString(" · "), resource.locator)
    val address = resource.locator?.takeIf { it.startsWith("https://") || it.startsWith("http://") }
    // without a browser on the phone the address can still be read
    if (address != null) ScheduleRow(resource.title, lines, { runCatching { browser.openUri(address) } })
    else Plain(resource.title, lines)
}

@Composable
private fun Report(report: StudyReport, today: LocalDate) {
    val words = words()
    val result = when (report.result) {
        StudyResult.Done -> stringResource(R.string.topic_done)
        StudyResult.Partial -> stringResource(R.string.learning_partial)
        StudyResult.Skipped -> stringResource(R.string.topic_skipped)
        StudyResult.QuizResult, StudyResult.Other -> null
    }
    val facts = listOfNotNull(words.shortDate(report.day, today), result, quiz(report.score, report.outOf), report.minutes?.let(words::duration))
    Plain(report.topic, listOf(facts.joinToString(" · ")))
}

@Composable
private fun Plain(title: String, lines: List<String>) =
    TitleAndLines(title, lines, Modifier.fillMaxWidth().padding(16.dp, 8.dp).semantics(mergeDescendants = true) {})
