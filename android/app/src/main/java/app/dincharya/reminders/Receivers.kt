package app.dincharya.reminders

import android.app.job.JobParameters
import android.app.job.JobService
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import app.dincharya.data.apiJson
import kotlinx.coroutines.Job
import kotlinx.coroutines.launch

/** The alarm, and the buttons of a notification. Only this app can send to it. */
class ReminderReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        val reminders = Reminders.of(context)
        val reminder = intent.getStringExtra(REMINDER)?.let { apiJson.decodeFromString(Reminder.serializer(), it) }
        working {
            when {
                intent.action == RING -> reminders.ring()
                reminder == null -> Unit
                intent.action == DONE -> reminders.done(reminder)
                intent.action == LATER -> reminders.later(reminder, intent.getIntExtra(MINUTES, 10))
            }
        }
    }
}

/** After a restart, an update, another time or another zone. Only Android can send these. */
class RestoreReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        if (intent.action in ACTIONS) Reminders.of(context).let { working { it.restore() } }
    }

    companion object {
        val ACTIONS = setOf(
            Intent.ACTION_BOOT_COMPLETED, Intent.ACTION_MY_PACKAGE_REPLACED, Intent.ACTION_TIME_CHANGED, Intent.ACTION_TIMEZONE_CHANGED,
            "android.app.action.SCHEDULE_EXACT_ALARM_PERMISSION_STATE_CHANGED",
        )
    }
}

private fun BroadcastReceiver.working(work: suspend () -> Unit) {
    val pending = goAsync()
    Reminders.background.launch { try { work() } finally { pending.finish() } }
}

/** Each hour, and some minutes later if something could not be sent. */
class ReminderJob : JobService() {
    private val running = mutableMapOf<Int, Job>()

    override fun onStartJob(params: JobParameters): Boolean {
        running[params.jobId] = Reminders.background.launch {
            val sent = Reminders.of(this@ReminderJob).refresh()
            jobFinished(params, params.jobId == SOON && !sent)
        }
        return true
    }

    override fun onStopJob(params: JobParameters): Boolean {
        running.remove(params.jobId)?.cancel()
        return params.jobId == SOON
    }
}
