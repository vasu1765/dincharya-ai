package app.dincharya.reminders

import android.app.AlarmManager
import android.app.Notification
import android.app.NotificationManager
import android.app.job.JobScheduler
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import androidx.test.core.app.ApplicationProvider
import app.dincharya.core.appClock
import app.dincharya.core.now
import app.dincharya.data.AppData
import app.dincharya.data.Language
import java.io.File
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.Shadows.shadowOf

@RunWith(RobolectricTestRunner::class)
class AndroidDeviceTest {
    private val context: Context = ApplicationProvider.getApplicationContext()
    private val device = AndroidDevice(context)
    private val notifications = context.getSystemService(NotificationManager::class.java)
    private val alarms = shadowOf(context.getSystemService(AlarmManager::class.java))
    private val now = appClock.now()
    private val bill = Reminder("7", "70", "Pay ₹1,200 rent", now.plusMinutes(15), now)

    @Test
    fun `the book survives the process, and a broken file is a new phone`() {
        val book = Book(channel = Channel.Both, checkedAt = now, reminders = listOf(bill)).rang(Ring(bill, now), now).later(bill, 10, now)
        device.save(book)
        assertEquals(book, AndroidDevice(context).load())
        File(context.noBackupFilesDir, "reminders.json").writeText("{")
        assertNull(AndroidDevice(context).load())
    }

    @Test
    fun `each reminder has its own alarm clock, which can be cancelled`() {
        device.setAlarm("1", now.plusHours(1))
        device.setAlarm("2", now.plusHours(2))
        device.setAlarm("1", now.plusHours(3))
        assertEquals(2, alarms.scheduledAlarms.size)
        assertTrue(alarms.scheduledAlarms.all { it.alarmClockInfo != null })
        device.cancelAlarm("1")
        assertEquals(now.plusHours(2).toInstant().toEpochMilli(), alarms.scheduledAlarms.single().alarmClockInfo!!.triggerTime)
    }

    @Test
    fun `the notification speaks the language of the app and hides amounts`() {
        val choices = AppData.of(context).choices
        choices.setLanguage(Language.Hi)
        choices.setShowAmounts(false)
        try {
            device.show(bill, now.minusHours(2))
            val shown = notifications.activeNotifications.single { it.tag == "7" }.notification
            assertTrue("1,200" !in shown.extras.getCharSequence(Notification.EXTRA_TITLE).toString())
            assertEquals(listOf("10 मिनट बाद", "1 घंटे बाद", "हो गया"), shown.actions.map { it.title.toString() })
            assertEquals("रिमाइंडर", shown.publicVersion.extras.getCharSequence(Notification.EXTRA_TITLE).toString())
            device.show(bill.copy(id = "8", study = true), null)
            assertEquals(2, notifications.activeNotifications.single { it.tag == "8" }.notification.actions.size)
            device.hide("7")
            assertEquals(listOf("8"), notifications.activeNotifications.map { it.tag })
        } finally {
            choices.setLanguage(Language.En)
            choices.setShowAmounts(true)
        }
    }

    @Test
    fun `what Android forbids is named and has its page`() {
        shadowOf(notifications).setNotificationsEnabled(false)
        assertTrue(Missing.NoPermission in device.missing())
        assertNotNull(systemSettings(context, Missing.NoPermission))
        assertNull(systemSettings(context, Missing.NotConfirmed))
    }

    @Test
    fun `jobs are planned once and taken back`() {
        val jobs = context.getSystemService(JobScheduler::class.java)
        repeat(2) { device.plan(hourly = true, soon = true) }
        assertEquals(setOf(HOURLY, SOON), jobs.allPendingJobs.map { it.id }.toSet())
        device.plan(hourly = false, soon = false)
        assertTrue(jobs.allPendingJobs.isEmpty())
    }

    @Test
    fun `restart, update, time and zone reach the receiver`() {
        for (action in RestoreReceiver.ACTIONS) {
            val found = context.packageManager.queryBroadcastReceivers(Intent(action).setPackage(context.packageName), PackageManager.MATCH_ALL)
            assertTrue(action, found.any { it.activityInfo.name == RestoreReceiver::class.java.name })
        }
    }
}
