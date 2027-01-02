package app.dincharya.reminders

import android.Manifest
import android.annotation.SuppressLint
import android.app.ActivityManager
import android.app.AlarmManager
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.job.JobInfo
import android.app.job.JobScheduler
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.content.res.Configuration
import android.content.res.Resources
import android.net.Uri
import android.os.Build
import android.provider.Settings
import android.util.AtomicFile
import app.dincharya.MainActivity
import app.dincharya.R
import app.dincharya.core.IST
import app.dincharya.core.appClock
import app.dincharya.core.today
import app.dincharya.data.AppData
import app.dincharya.data.apiJson
import app.dincharya.ui.Language
import app.dincharya.ui.areas.hidingAmounts
import app.dincharya.ui.components.Words
import java.io.File
import java.io.IOException
import java.time.OffsetDateTime
import java.util.Locale
import kotlinx.serialization.SerializationException

class AndroidDevice(private val context: Context) : Device {
    private val file = AtomicFile(File(context.noBackupFilesDir, "reminders.json"))
    private val alarms = context.getSystemService(AlarmManager::class.java)
    private val notifications = context.getSystemService(NotificationManager::class.java)
    private val jobs = context.getSystemService(JobScheduler::class.java)

    /** A file that cannot be read makes this a new phone: nothing waits for it, and the owner chooses again. */
    override fun load(): Book? = try {
        apiJson.decodeFromString(Book.serializer(), file.readFully().decodeToString())
    } catch (_: IOException) {
        null
    } catch (_: SerializationException) {
        null
    } catch (_: IllegalArgumentException) {
        null
    }

    override fun save(book: Book) {
        val out = file.startWrite()
        try {
            out.write(apiJson.encodeToString(Book.serializer(), book).toByteArray())
            file.finishWrite(out)
        } catch (error: IOException) {
            file.failWrite(out)
            throw error
        }
    }

    override fun missing() = buildList {
        if (!notifications.areNotificationsEnabled()) add(Missing.NoPermission)
        if (notifications.getNotificationChannel(CHANNEL)?.importance == NotificationManager.IMPORTANCE_NONE) add(Missing.ChannelOff)
        if (Build.VERSION.SDK_INT >= 31 && !alarms.canScheduleExactAlarms()) add(Missing.NoExactAlarms)
        if (Build.VERSION.SDK_INT >= 28 && context.getSystemService(ActivityManager::class.java).isBackgroundRestricted) add(Missing.BatteryLimited)
    }

    @SuppressLint("MissingPermission")                          // missing() is asked first; USE_EXACT_ALARM is in the manifest
    override fun setAlarm(key: String, at: OffsetDateTime) =
        alarms.setAlarmClock(AlarmManager.AlarmClockInfo(at.toInstant().toEpochMilli(), openApp()), ringing(key))

    override fun cancelAlarm(key: String) = alarms.cancel(ringing(key))

    private fun ringing(key: String) = PendingIntent.getBroadcast(
        context, 0, Intent(context, ReminderReceiver::class.java).setAction(RING).setData(Uri.parse("reminder:$key")).addFlags(Intent.FLAG_RECEIVER_FOREGROUND),
        PendingIntent.FLAG_IMMUTABLE,
    )

    private fun openApp() = PendingIntent.getActivity(
        context, 0, Intent(context, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_SINGLE_TOP), PendingIntent.FLAG_IMMUTABLE,
    )

    override fun show(reminder: Reminder, uncheckedSince: OffsetDateTime?) {
        val texts = texts()
        val words = Words(texts)
        val starts = reminder.starts.atZoneSameInstant(IST)
        val time = words.time(starts.toLocalTime())
        val lines = listOfNotNull(
            if (starts.toLocalDate() == appClock.today()) time else "${words.shortDate(starts.toLocalDate())}, $time",
            uncheckedSince?.let { texts.getString(R.string.reminder_unchecked, it.atZoneSameInstant(IST).run { "${words.shortDay(toLocalDate())}, ${words.time(toLocalTime())}" }) },
        )
        val title = reminder.title.hidingAmounts(!AppData.of(context).choices.showAmounts.value)
        val notification = builder(texts).setContentTitle(title).setContentText(lines.first()).setWhen(reminder.due.toInstant().toEpochMilli()).setShowWhen(true)
            .setStyle(Notification.BigTextStyle().bigText(lines.joinToString("\n")))
            .addAction(button(texts, R.string.reminder_later_10, LATER, reminder, 10))
            .addAction(button(texts, R.string.reminder_later_60, LATER, reminder, 60))
        if (!reminder.study) notification.addAction(button(texts, R.string.reminder_done, DONE, reminder))
        notifications.notify(reminder.id, 1, notification.build())
    }

    private fun button(texts: Resources, label: Int, action: String, reminder: Reminder, minutes: Int = 0) = Notification.Action.Builder(
        null, texts.getString(label),
        PendingIntent.getBroadcast(
            context, 0,
            Intent(context, ReminderReceiver::class.java).setAction(action).setData(Uri.parse("reminder:${reminder.id}/$minutes"))
                .putExtra(REMINDER, apiJson.encodeToString(Reminder.serializer(), reminder)).putExtra(MINUTES, minutes).addFlags(Intent.FLAG_RECEIVER_FOREGROUND),
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT,
        ),
    ).build()

    override fun hide(reminderId: String) = notifications.cancel(reminderId, 1)

    /** This app shows no other notifications. */
    override fun hideAll() = notifications.cancelAll()

    override fun showOverdue(count: Int) {
        val texts = texts()
        notifications.notify(OVERDUE, 2, builder(texts).setContentTitle(texts.getQuantityString(R.plurals.reminders_overdue, count, count)).setAutoCancel(true).build())
    }

    private fun builder(texts: Resources): Notification.Builder {
        // Making it again only changes its name; sound and importance stay as the owner set them.
        notifications.createNotificationChannel(NotificationChannel(CHANNEL, texts.getString(R.string.reminder_channel), NotificationManager.IMPORTANCE_HIGH))
        val locked = Notification.Builder(context, CHANNEL).setSmallIcon(R.drawable.event_repeat).setContentTitle(texts.getString(R.string.reminder_locked)).build()
        return Notification.Builder(context, CHANNEL).setSmallIcon(R.drawable.event_repeat).setCategory(Notification.CATEGORY_REMINDER)
            .setVisibility(Notification.VISIBILITY_PRIVATE).setPublicVersion(locked).setContentIntent(openApp())
    }

    /** The texts in the saved language, as the screens show them. */
    private fun texts(): Resources {
        val configuration = Configuration(context.resources.configuration)
        Language.of(AppData.of(context).choices.language.value)?.let { configuration.setLocale(Locale.forLanguageTag(it.tag)) }
        return context.createConfigurationContext(configuration).resources
    }

    /** No condition on the network: at home it may lead to the laptop without leading to the internet. */
    override fun plan(hourly: Boolean, soon: Boolean) {
        val job = ComponentName(context, ReminderJob::class.java)
        if (!hourly) jobs.cancel(HOURLY) else if (jobs.getPendingJob(HOURLY) == null)
            jobs.schedule(JobInfo.Builder(HOURLY, job).setPeriodic(HOUR).setPersisted(true).build())
        if (!soon) jobs.cancel(SOON) else if (jobs.getPendingJob(SOON) == null)
            jobs.schedule(JobInfo.Builder(SOON, job).setMinimumLatency(MINUTE).setBackoffCriteria(MINUTE, JobInfo.BACKOFF_POLICY_EXPONENTIAL).setPersisted(true).build())
    }

    companion object {
        fun permissionToAsk(context: Context): String? = if (Build.VERSION.SDK_INT < 33) null else
            Manifest.permission.POST_NOTIFICATIONS.takeIf { context.checkSelfPermission(it) != PackageManager.PERMISSION_GRANTED }
    }
}

internal fun systemSettings(context: Context, missing: Missing): Intent? {
    val app = Uri.parse("package:${context.packageName}")
    return when (missing) {
        Missing.NoPermission -> Intent(Settings.ACTION_APP_NOTIFICATION_SETTINGS).putExtra(Settings.EXTRA_APP_PACKAGE, context.packageName)
        Missing.ChannelOff -> Intent(Settings.ACTION_CHANNEL_NOTIFICATION_SETTINGS).putExtra(Settings.EXTRA_APP_PACKAGE, context.packageName)
            .putExtra(Settings.EXTRA_CHANNEL_ID, CHANNEL)
        Missing.NoExactAlarms -> if (Build.VERSION.SDK_INT >= 31) Intent(Settings.ACTION_REQUEST_SCHEDULE_EXACT_ALARM, app) else null
        Missing.BatteryLimited -> Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, app)
        Missing.OtherPhone, Missing.NotConfirmed -> null
    }
}

internal const val RING = "app.dincharya.reminders.RING"
internal const val DONE = "app.dincharya.reminders.DONE"
internal const val LATER = "app.dincharya.reminders.LATER"
internal const val REMINDER = "reminder"
internal const val MINUTES = "minutes"
internal const val CHANNEL = "reminders"
private const val OVERDUE = "overdue"
internal const val HOURLY = 1
internal const val SOON = 2
private const val MINUTE = 60_000L
private const val HOUR = 60 * MINUTE
