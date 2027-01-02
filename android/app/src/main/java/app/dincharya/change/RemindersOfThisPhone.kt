package app.dincharya.change

import android.content.Context
import app.dincharya.reminders.Reminders
import app.dincharya.reminders.What
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.flow.SharingStarted
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.flow.stateIn
import kotlinx.coroutines.launch

/** [Reminders] in the words of the pages. */
class RemindersOfThisPhone(private val context: Context, private val reminders: Reminders = Reminders.of(context)) : PhoneReminders {
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Default)

    override val state = reminders.state.map(::inWords).stateIn(scope, SharingStarted.Eagerly, inWords(reminders.state.value))

    override suspend fun choose(channel: Channel): Boolean {
        reminders.choose(app.dincharya.reminders.Channel.valueOf(channel.name))
        return reminders.state.value.channel.name == channel.name          // the answer may be lost although it counts: what was read afterwards decides
    }

    override fun refresh(always: Boolean) { scope.launch { reminders.refresh(always) } }

    override fun settingsFor(missing: Missing) = Reminders.settingsFor(context, app.dincharya.reminders.Missing.valueOf(missing.name))
}

internal fun inWords(state: app.dincharya.reminders.RemindersState) = RemindersState(
    // before the laptop was asked, the phone only assumes Telegram
    channel = Channel.valueOf(state.channel.name).takeIf { state.checkedAt != null || state.stopped },
    nextTitle = state.next?.reminder?.title,
    nextAt = state.next?.at,
    armed = state.armed,
    checkedAt = state.checkedAt,
    unsent = state.unsent.filter { it.what != What.Shown }.map { Unsent(it.what == What.Done, it.reminder.title, it.at) },
    missing = state.missing.map { Missing.valueOf(it.name) }.toSet(),
    stopped = state.stopped,
)
