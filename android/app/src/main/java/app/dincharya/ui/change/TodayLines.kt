package app.dincharya.ui.change

import androidx.compose.foundation.layout.BoxScope
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.material3.FloatingActionButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import app.dincharya.R
import app.dincharya.change.Changes
import app.dincharya.change.Channel
import app.dincharya.change.Look
import app.dincharya.change.Result
import app.dincharya.change.Unfinished
import app.dincharya.change.changes
import app.dincharya.change.seek
import app.dincharya.data.AppData
import app.dincharya.ui.Navigator
import app.dincharya.ui.Routes
import app.dincharya.ui.areas.hidingAmounts
import app.dincharya.ui.components.AppIcon
import app.dincharya.ui.components.AppText
import app.dincharya.ui.components.NoticeLine
import java.time.LocalDate
import kotlinx.coroutines.delay

/** Above the list of Today: a change without a known result, what is not sent yet, and a phone that may not ring. */
@Composable
internal fun ChangeNotices(data: AppData, hide: Boolean, today: LocalDate, nav: Navigator) {
    val changes = changes(data)
    val unfinished by changes.unfinished.list.collectAsStateWithLifecycle()
    val reminders by changes.reminders.state.collectAsStateWithLifecycle()
    val open = { nav.open(Routes.PHONE_REMINDERS); Unit }
    Column {
        for (one in unfinished) key(one.id) { UnfinishedLine(changes, one, hide) { data.repository.refresh() } }
        for (one in reminders.unsent) NoticeLine(stringResource(R.string.unsent_today, one.inWords(hide, today)), open)
        if (reminders.stopped) NoticeLine(stringResource(R.string.phone_stopped), open)
        else if (reminders.channel != null && reminders.channel != Channel.Telegram && reminders.missing.isNotEmpty()) NoticeLine(stringResource(R.string.may_not_ring), open)
    }
}

/** Only asks; it never hands anything in again. */
@Composable
private fun UnfinishedLine(changes: Changes, one: Unfinished.One, hide: Boolean, onSaved: () -> Unit) {
    var saved by remember { mutableStateOf<Boolean?>(null) }
    var error by remember { mutableStateOf(false) }
    LaunchedEffect(one.id) {
        var pause = 1_000L
        var unknown = 0L
        while (saved == null && !error) {
            when (val look = changes.calls.seek(one.id)) {
                is Look.Done -> { saved = look.result is Result.Saved; if (saved == true) { changes.saved(); onSaved() } }
                is Look.Refused -> if (look.code == "internal") error = true else saved = false
                // A lookup can overtake the original request, but not by a minute: then it never arrived.
                is Look.NotHandedIn -> if (unknown >= 60_000) saved = false else { delay(pause); unknown += pause; pause = (pause * 2).coerceAtMost(15_000) }
                Look.Waiting, is Look.Unsure -> { delay(pause); pause = (pause * 2).coerceAtMost(15_000) }
            }
        }
    }
    val name = one.title.ifBlank { stringResource(R.string.unfinished_plain) }.hidingAmounts(hide)
    if (error) return NoticeLine(stringResource(R.string.unfinished_error, name), { changes.unfinished.remove(one.id) })
    when (saved) {
        null -> NoticeLine(stringResource(R.string.unfinished_one, name), null)
        true -> NoticeLine(stringResource(R.string.unfinished_saved, name), { changes.unfinished.remove(one.id) })
        false -> NoticeLine(stringResource(R.string.unfinished_not, name), { changes.unfinished.remove(one.id) })
    }
}

/** Bottom right, with its word. Its own row keeps it clear of the list at large text sizes. */
@Composable
internal fun BoxScope.AddButton(onClick: () -> Unit) = FloatingActionButton(
    onClick, Modifier.align(Alignment.BottomEnd).padding(16.dp), MaterialTheme.shapes.medium,
    MaterialTheme.colorScheme.primary, MaterialTheme.colorScheme.onPrimary,
) {
    Row(Modifier.padding(start = 16.dp, top = 12.dp, end = 20.dp, bottom = 12.dp), verticalAlignment = Alignment.CenterVertically) {
        AppIcon(R.drawable.add)
        Spacer(Modifier.width(8.dp))
        AppText(stringResource(R.string.add), style = MaterialTheme.typography.labelLarge.copy(fontWeight = FontWeight.SemiBold))
    }
}
