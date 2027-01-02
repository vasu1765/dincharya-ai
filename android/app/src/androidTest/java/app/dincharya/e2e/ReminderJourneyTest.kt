package app.dincharya.e2e

import android.app.Notification
import android.app.NotificationManager
import android.os.SystemClock
import androidx.test.ext.junit.runners.AndroidJUnit4
import app.dincharya.R
import app.dincharya.core.IST
import app.dincharya.reminders.Reminders
import java.time.Duration
import java.time.LocalDateTime
import java.time.format.DateTimeFormatter
import java.time.temporal.ChronoUnit
import kotlinx.coroutines.launch
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith

/**
 * Two real reminders at their real minutes, about five minutes in all. The first rings while the laptop is there: Done on the phone counts in
 * Telegram and nothing is sent. The second rings while the service is away: exactly one backup comes, also after the phone is heard again.
 */
@RunWith(AndroidJUnit4::class)
class ReminderJourneyTest : Journey() {
    private val notifications = app.getSystemService(NotificationManager::class.java)
    private val backup = "Backup: your phone has not confirmed this reminder."

    private fun named(name: String) = "$name " + (System.nanoTime() / 1000 % 10_000_000).toString().map { 'g' + (it - '0') }.joinToString("")

    @Before
    fun start() = connected()

    @After
    fun telegramAlone() {
        if (token.isEmpty()) return
        backend("api on")
        channel(R.string.channel_telegram)
        notifications.cancelAll()
    }

    @Test
    fun thePhoneFirst() {
        val (first, second) = named("Gong") to named("Bell")
        val minute = LocalDateTime.now(IST).plusSeconds(90).truncatedTo(ChronoUnit.MINUTES).plusMinutes(1)
        backend("mark")
        for ((name, at) in listOf(first to minute, second to minute.plusMinutes(1)))
            backend("confirm Schedule $name on ${at.toLocalDate()} at ${at.format(DateTimeFormatter.ofPattern("HH:mm"))} for 1 minute; at start")
        channel(R.string.channel_phone)
        see(word(R.string.reminders_set), first)
        assertEquals("the phone is not ready", emptyList<Any>(), Reminders.of(app).state.value.missing)

        rings(first, minute)
        assertEquals("nothing", backend("sent $first ·"))
        press(first, R.string.reminder_done)
        proves("reminder $first", "cancelled done=1 phone=shown,done")

        backend("api off")
        val due = minute.plusMinutes(1)
        rings(second, due)
        waitFor(due.plusSeconds(85))
        assertEquals("before the 90 seconds are over", "nothing", backend("sent $second ·"))
        proves("sent $second ·", backup, "[Done]", millis = 30_000)
        backend("api on")
        see(word(R.string.reminders_title))
        Reminders.refreshSoon(app)
        proves("reminder $second", "sent done=0 phone=shown", millis = 30_000)
        Thread.sleep(5_000)
        assertEquals("one backup", 1, backup.toRegex(RegexOption.LITERAL).findAll(backend("sent $second ·")).count())
        assertEquals("Done on the phone, and still a message", "nothing", backend("sent $first ·"))

        press(second, R.string.reminder_done)                            // after the backup: its message says so
        proves("sent $second ·", "Done on the phone.")
        proves("reminder $second", "sent done=1 phone=shown,done")
    }

    /** Counts at once; the laptop answers before the mark moves. */
    private fun channel(title: Int) {
        first(R.string.settings)
        tap(R.string.reminders_title)
        press(word(title))
        until("the choice is stored", 30_000) { Reminders.of(app).state.value.let { it.channel.name == if (title == R.string.channel_phone) "PhoneFirst" else "Telegram" } }
        if (title == R.string.channel_phone) until("the laptop knows it", 30_000) { Reminders.of(app).state.value.let { it.confirmedAt != null && it.armed >= 2 } }
    }

    private fun shown(name: String): Notification? = notifications.activeNotifications.map { it.notification }.find { it.extras.getString(Notification.EXTRA_TITLE) == name }

    /** Not before its minute, and at most ten seconds after it. */
    private fun rings(name: String, at: LocalDateTime) {
        waitFor(at.minusSeconds(3))
        assertEquals("too early", null, shown(name))
        waitFor(at)
        until("the reminder $name", 12_000) {
            if (Rehearsal.on) Reminders.background.launch { Reminders.of(app).ring() }       // no alarm rings there
            shown(name) != null
        }
        assertTrue("late", Duration.between(at, LocalDateTime.now(IST)).seconds <= 12)
    }

    private fun press(name: String, button: Int) =
        checkNotNull(shown(name)) { "no notification" }.actions.first { "${it.title}" == word(button) }.actionIntent.send()

    private fun waitFor(at: LocalDateTime) = until("the minute", 200_000) { SystemClock.sleep(200); LocalDateTime.now(IST) >= at }
}
