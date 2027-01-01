package app.dincharya.ui.reflection

import android.view.WindowManager
import androidx.activity.compose.LocalActivity
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.material3.MaterialTheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.getValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import app.dincharya.R
import app.dincharya.data.AppData
import app.dincharya.data.Reflection
import app.dincharya.ui.Navigator
import app.dincharya.ui.Routes
import app.dincharya.ui.areas.Scrolling
import app.dincharya.ui.components.AppIcon
import app.dincharya.ui.components.AppText
import app.dincharya.ui.components.CopyCommand
import app.dincharya.ui.components.CountPair
import app.dincharya.ui.components.EmptyText
import app.dincharya.ui.components.Part
import app.dincharya.ui.components.PartTopBar
import app.dincharya.ui.components.QuestionRow
import app.dincharya.ui.components.Screen
import app.dincharya.ui.components.SecondLine
import app.dincharya.ui.components.SectionTitle
import app.dincharya.ui.components.rememberNow
import app.dincharya.ui.components.words
import app.dincharya.ui.loaded
import app.dincharya.ui.screenState

/** The time, two counts and the questions. Questions stay visible when no time is set. */
@Composable
fun ReflectionScreen(data: AppData, nav: Navigator) {
    NoPreview()
    val answer by loaded(data) { data.repository.reflection() }
    val today = rememberNow(data.clock).toLocalDate()
    Screen(
        {
            PartTopBar(
                stringResource(R.string.reflection), part = Part.Reflection,
                off = answer.data?.let { it.time == null } == true, onBack = nav::back,
            )
        },
        answer.screenState(), today, data.repository::refresh, { nav.open(Routes.CONNECTION) },
    ) { reflection ->
        Scrolling {
            Time(reflection)
            SectionTitle(stringResource(R.string.reflection_last_days))
            if (reflection.written == 0 && reflection.skipped == 0) AppText(stringResource(R.string.reflection_nothing), Modifier.padding(16.dp, 4.dp))
            else CountPair(reflection.written, reflection.skipped)
            SectionTitle(stringResource(R.string.reflection_questions))
            if (reflection.questions.isEmpty())
                EmptyText(stringResource(R.string.reflection_none), example = "/chintan add What went well today?")
            reflection.questions.forEachIndexed { index, question -> QuestionRow(index + 1, question) }
            Row(Modifier.fillMaxWidth().padding(16.dp, 20.dp).semantics(mergeDescendants = true) {}) {
                AppIcon(R.drawable.lock, size = 20, tint = MaterialTheme.colorScheme.onSurfaceVariant)
                Spacer(Modifier.width(12.dp))
                SecondLine(stringResource(R.string.reflection_privacy))
            }
        }
    }
}

@Composable
private fun Time(reflection: Reflection) = Column(Modifier.fillMaxWidth().padding(16.dp, 12.dp)) {
    val time = reflection.time
    if (time != null) Column(Modifier.semantics(mergeDescendants = true) {}) {
        SecondLine(stringResource(R.string.reflection_time))
        AppText(words().time(time), style = MaterialTheme.typography.headlineLarge)
    } else {
        AppText(stringResource(R.string.reflection_no_time))
        CopyCommand(Part.Reflection.command, Modifier.padding(top = 12.dp))
    }
}

/** While this screen is open, the recent apps show no picture of it. */
@Composable
private fun NoPreview() {
    val window = LocalActivity.current?.window ?: return
    DisposableEffect(window) {
        window.addFlags(WindowManager.LayoutParams.FLAG_SECURE)
        onDispose { window.clearFlags(WindowManager.LayoutParams.FLAG_SECURE) }
    }
}
