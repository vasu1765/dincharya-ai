package app.dincharya.ui.change

import android.Manifest
import android.content.pm.PackageManager
import android.os.Build
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.selection.selectableGroup
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.RadioButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import app.dincharya.R
import app.dincharya.change.Channel
import app.dincharya.change.Missing
import app.dincharya.change.PhoneReminders
import app.dincharya.change.Unsent
import app.dincharya.change.changes
import app.dincharya.data.AppData
import app.dincharya.ui.Navigator
import app.dincharya.ui.areas.hidesAmounts
import app.dincharya.ui.areas.hidingAmounts
import app.dincharya.ui.components.AppText
import app.dincharya.ui.components.FactRow
import app.dincharya.ui.components.PartTopBar
import app.dincharya.ui.components.ProgressLine
import app.dincharya.ui.components.SecondLine
import app.dincharya.ui.components.SectionTitle
import app.dincharya.ui.components.TitleAndLines
import app.dincharya.ui.components.rememberNow
import app.dincharya.ui.components.words
import app.dincharya.ui.inIndia
import java.time.LocalDate
import kotlinx.coroutines.launch

/** Where reminders come, and whether this phone rings in time. DESIGN section 7. */
@Composable
fun RemindersScreen(data: AppData, nav: Navigator) {
    val reminders = changes(data).reminders
    val state by reminders.state.collectAsStateWithLifecycle()
    val today = rememberNow(data.clock).toLocalDate()
    val hide = hidesAmounts(data)
    val words = words()
    LaunchedEffect(reminders) { reminders.refresh() }
    Column(Modifier.fillMaxSize()) {
        PartTopBar(stringResource(R.string.reminders_title), onBack = nav::back)
        Column(Modifier.fillMaxWidth().verticalScroll(rememberScrollState()).padding(bottom = 24.dp)) {
            SectionTitle(stringResource(R.string.reminders_where))
            Channels(reminders, state.channel)
            SectionTitle(stringResource(R.string.this_phone))
            for (missing in state.missing) MissingRow(reminders, missing)
            if (state.channel != null && state.channel != Channel.Telegram) {
                state.nextAt?.let { at ->
                    val time = words.moment(at.inIndia(), today)
                    FactRow(stringResource(R.string.next_reminder), state.nextTitle?.let { "$time · ${it.hidingAmounts(hide)}" } ?: time)
                }
                FactRow(stringResource(R.string.reminders_set), "${state.armed}")
            }
            FactRow(stringResource(R.string.reminders_checked), state.checkedAt?.let { words.moment(it.inIndia(), today) } ?: stringResource(R.string.settings_not_yet))
            if (state.unsent.isNotEmpty()) {
                SectionTitle(stringResource(R.string.not_sent_yet))
                for (one in state.unsent) AppText(one.inWords(hide, today), Modifier.padding(16.dp, 4.dp))
            }
            SecondLine(stringResource(R.string.alarm_sign), Modifier.padding(start = 16.dp, top = 16.dp, end = 16.dp))
            SecondLine(stringResource(R.string.stays_telegram), Modifier.padding(16.dp, 8.dp))
        }
    }
}

@Composable
internal fun Unsent.inWords(hide: Boolean, today: LocalDate) =
    stringResource(if (done) R.string.unsent_done else R.string.unsent_later, title.hidingAmounts(hide), words().moment(at.inIndia(), today))

/** Counts at once. The question of Android comes before the phone is chosen; after a refusal Telegram goes on alone. */
@Composable
private fun Channels(reminders: PhoneReminders, chosen: Channel?) {
    val scope = rememberCoroutineScope()
    val context = LocalContext.current
    var busy by remember { mutableStateOf(false) }
    var refused by remember { mutableStateOf(false) }
    var wanted by rememberSaveable { mutableStateOf<Channel?>(null) }
    fun choose(channel: Channel) {
        busy = true
        refused = false
        scope.launch { refused = !reminders.choose(channel); busy = false }
    }
    val question = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { allowed ->
        wanted?.takeIf { allowed }?.let(::choose)
        wanted = null
        reminders.refresh()
    }
    fun press(channel: Channel) {
        val allowed = Build.VERSION.SDK_INT < 33 ||
            context.checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) == PackageManager.PERMISSION_GRANTED
        if (channel == Channel.Telegram || allowed) choose(channel)
        else { wanted = channel; question.launch(Manifest.permission.POST_NOTIFICATIONS) }
    }
    if (chosen == null) SecondLine(stringResource(R.string.channel_unknown), Modifier.padding(16.dp, 4.dp))
    Column(Modifier.fillMaxWidth().selectableGroup()) {
        for (channel in Channel.entries) Row(
            Modifier.fillMaxWidth().selectable(channel == chosen, enabled = !busy && chosen != null, role = Role.RadioButton) { press(channel) }
                .heightIn(min = 48.dp).padding(16.dp, 10.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            RadioButton(channel == chosen, null)
            Spacer(Modifier.width(14.dp))
            TitleAndLines(stringResource(channel.title), listOf(stringResource(channel.note)), Modifier.weight(1f))
        }
    }
    if (busy) ProgressLine()
    if (refused) MissingText(stringResource(R.string.channel_not_taken), Modifier.padding(16.dp, 4.dp))
}

private val Channel.title get() = when (this) {
    Channel.Telegram -> R.string.channel_telegram
    Channel.PhoneFirst -> R.string.channel_phone
    Channel.Both -> R.string.channel_both
}
private val Channel.note get() = when (this) {
    Channel.Telegram -> R.string.channel_telegram_note
    Channel.PhoneFirst -> R.string.channel_phone_note
    Channel.Both -> R.string.channel_both_note
}

@Composable
private fun MissingRow(reminders: PhoneReminders, missing: Missing) {
    val context = LocalContext.current
    val way = reminders.settingsFor(missing)
    val text = when (missing) {
        Missing.OtherPhone -> R.string.missing_other
        Missing.NoPermission -> R.string.missing_permission
        Missing.ChannelOff -> R.string.missing_channel
        Missing.NoExactAlarms -> R.string.missing_exact
        Missing.BatteryLimited -> R.string.missing_battery
        Missing.NotConfirmed -> R.string.missing_confirmed
    }
    ActionLine(
        R.drawable.notifications, stringResource(text), if (way == null) null else stringResource(R.string.open_android),
        way?.let { { runCatching { context.startActivity(it) } } },
    )
}
