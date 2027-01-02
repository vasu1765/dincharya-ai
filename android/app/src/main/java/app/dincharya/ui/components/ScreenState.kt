package app.dincharya.ui.components

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxScope
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.TextButton
import androidx.compose.material3.pulltorefresh.PullToRefreshBox
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.setValue
import androidx.compose.runtime.snapshotFlow
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import app.dincharya.R
import java.time.LocalDate
import java.time.LocalDateTime
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.first

/** What a screen can show: DESIGN section 3. An empty list and a part that is off are [Ready]; see [EmptyText], [PartOff]. */
sealed interface ScreenState<out T> {
    /** Nothing is saved yet and the first answer is on its way. */
    data object Loading : ScreenState<Nothing>

    /** Saved or fresh data. */
    data class Ready<T>(val value: T, val status: DataStatus = DataStatus()) : ScreenState<T>

    /** Offline, and nothing is saved for this view. [text] says it in other words: "No saved list for today." */
    data class NotSaved(val text: String? = null) : ScreenState<Nothing>

    /** The laptop answered, but not with something readable, and nothing is saved. */
    data object Unreadable : ScreenState<Nothing>

    /** The token is missing or wrong. */
    data object NoToken : ScreenState<Nothing>
}

/** The lines above the data. [offlineAsOf] is the time of the saved answer when the laptop cannot be reached. */
data class DataStatus(val loading: Boolean = false, val offlineAsOf: LocalDateTime? = null, val unreadable: Boolean = false)

/**
 * The frame of every screen: [header] stays, below it the state. The data scrolls by itself (`LazyColumn` or
 * `verticalScroll`); pulling it down calls [onRefresh]. [add] is the place of the Add button of M12, bottom right.
 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun <T> Screen(
    header: @Composable () -> Unit,
    state: ScreenState<T>,
    today: LocalDate,
    onRefresh: () -> Unit,
    onConnect: () -> Unit,
    modifier: Modifier = Modifier,
    add: (@Composable BoxScope.() -> Unit)? = null,
    content: @Composable (T) -> Unit,
) = Column(modifier.fillMaxSize()) {
    header()
    val loading = (state as? ScreenState.Ready)?.status?.loading ?: (state is ScreenState.Loading)
    val stillLoading by rememberUpdatedState(loading)
    var pulled by remember { mutableStateOf(false) }
    LaunchedEffect(pulled) {
        if (pulled) { delay(400); snapshotFlow { stillLoading }.first { !it }; pulled = false }
    }
    Box(Modifier.fillMaxWidth().height(2.dp)) {
        if (loading && !pulled && state is ScreenState.Ready) ProgressLine()
    }
    PullToRefreshBox(pulled, { pulled = true; onRefresh() }, Modifier.weight(1f).fillMaxWidth()) {
        Column(Modifier.fillMaxSize()) {
            Box(Modifier.weight(1f)) {
                when (state) {
                    ScreenState.Loading -> Scrolled { LoadingLines() }
                    is ScreenState.NotSaved -> Scrolled { Problem(state.text ?: stringResource(R.string.not_saved), onRefresh) }
                    ScreenState.Unreadable -> Scrolled { Problem(stringResource(R.string.unreadable), onRefresh) }
                    ScreenState.NoToken -> Scrolled { NotConnected(onConnect) }
                    is ScreenState.Ready -> Column(Modifier.fillMaxSize()) {
                        state.status.offlineAsOf?.let { StaleBanner(it, today, Modifier.padding(bottom = 12.dp)) }
                        if (state.status.unreadable) ErrorLine(stringResource(R.string.unreadable), onRefresh)
                        Box(Modifier.weight(1f)) { content(state.value) }
                    }
                }
            }
            if (add != null) Box(Modifier.fillMaxWidth()) { add() }
        }
    }
}

/** A thin line under the title while saved data is shown and a new answer is on its way. */
@Composable
fun ProgressLine(modifier: Modifier = Modifier) {
    val label = stringResource(R.string.loading)
    LinearProgressIndicator(
        modifier.fillMaxWidth().height(2.dp).semantics { contentDescription = label },
        MaterialTheme.colorScheme.primary, MaterialTheme.colorScheme.surface,
    )
}

/** Pulling down must also work where nothing scrolls. */
@Composable
private fun Scrolled(content: @Composable () -> Unit) =
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState())) { content() }

/** Three still lines after 300 ms; after 5 s also a word. */
@Composable
fun LoadingLines(modifier: Modifier = Modifier) {
    var stage by remember { mutableStateOf(0) }
    LaunchedEffect(Unit) { delay(300); stage = 1; delay(4_700); stage = 2 }
    val label = stringResource(R.string.loading)
    if (stage > 0) Column(modifier.fillMaxWidth().padding(16.dp).testTag("loading")) {
        Column(Modifier.semantics { contentDescription = label }) {
            for (part in listOf(0.9f, 0.7f, 0.5f)) Box(
                Modifier.padding(vertical = 10.dp).fillMaxWidth(part).height(16.dp)
                    .background(MaterialTheme.colorScheme.outlineVariant, CircleShape),
            )
        }
        if (stage > 1) SecondLine(stringResource(R.string.still_loading), Modifier.padding(top = 12.dp).semantics { liveRegion = LiveRegionMode.Polite })
    }
}

@Composable
private fun Problem(text: String, onRetry: () -> Unit) = Column(Modifier.fillMaxWidth().padding(16.dp, 24.dp)) {
    AppText(text, Modifier.semantics { liveRegion = LiveRegionMode.Polite }, MaterialTheme.typography.bodyLarge)
    Button(onRetry, Modifier.padding(top = 16.dp).heightIn(min = 48.dp), shape = MaterialTheme.shapes.medium) {
        AppText(stringResource(R.string.try_again), style = MaterialTheme.typography.labelLarge)
    }
}

@Composable
private fun NotConnected(onConnect: () -> Unit) = Column(Modifier.fillMaxWidth().padding(16.dp, 40.dp)) {
    AppText(stringResource(R.string.no_token), Modifier.semantics { heading() }, MaterialTheme.typography.headlineSmall)
    Button(onConnect, Modifier.padding(top = 16.dp).heightIn(min = 48.dp), shape = MaterialTheme.shapes.medium) {
        AppText(stringResource(R.string.connect), style = MaterialTheme.typography.labelLarge)
    }
}

/** An error of the app or the laptop above data that stays visible. With large text the button stands below. */
@Composable
fun ErrorLine(text: String, onRetry: () -> Unit, modifier: Modifier = Modifier) {
    val message = @Composable { space: Modifier ->
        AppText(
            text, space.semantics { liveRegion = LiveRegionMode.Polite },
            MaterialTheme.typography.bodyMedium, MaterialTheme.colorScheme.error,
        )
    }
    val button = @Composable {
        TextButton(onRetry, Modifier.heightIn(min = 48.dp)) {
            AppText(stringResource(R.string.try_again), style = MaterialTheme.typography.labelLarge)
        }
    }
    if (largeText) Column(modifier.fillMaxWidth().padding(horizontal = 4.dp)) { message(Modifier.padding(horizontal = 12.dp)); button() }
    else Row(modifier.fillMaxWidth().padding(start = 16.dp, end = 4.dp), verticalAlignment = Alignment.CenterVertically) {
        message(Modifier.weight(1f)); button()
    }
}

/** Nothing there yet: one sentence, and one example that works in Telegram. */
@Composable
fun EmptyText(sentence: String, modifier: Modifier = Modifier, example: String? = null) =
    Column(modifier.fillMaxWidth().padding(16.dp, 12.dp)) {
        AppText(sentence)
        if (example != null) {
            SecondLine(stringResource(R.string.send_in_telegram), Modifier.padding(top = 12.dp))
            CopyCommand(example, Modifier.padding(top = 8.dp))
        }
    }

/** A part that is off: its name, what it does, the command that turns it on, and that nothing is lost. */
@Composable
fun PartOff(part: Part, modifier: Modifier = Modifier) = Column(modifier.fillMaxWidth().padding(16.dp, 32.dp)) {
    AppText(stringResource(part.off), Modifier.semantics { heading() }, MaterialTheme.typography.headlineSmall)
    AppText(stringResource(part.purpose), Modifier.padding(top = 12.dp))
    AppText(stringResource(R.string.turn_on), Modifier.padding(top = 12.dp))
    CopyCommand(part.command, Modifier.padding(top = 12.dp))
    SecondLine(stringResource(part.kept), Modifier.padding(top = 12.dp))
}
