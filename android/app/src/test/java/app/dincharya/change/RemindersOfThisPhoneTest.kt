package app.dincharya.change

import app.dincharya.data.exampleClock
import app.dincharya.core.now
import app.dincharya.reminders.Receipt
import app.dincharya.reminders.Reminder
import app.dincharya.reminders.Ring
import app.dincharya.reminders.What
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class RemindersOfThisPhoneTest {
    private val at = exampleClock.now()
    private val reminder = Reminder("r1", "e1", "Dentist", at, at)

    @Test
    fun `the pages have a name for every channel and every trouble of the reminders`() {
        assertEquals(app.dincharya.reminders.Channel.entries.map { it.name }, Channel.entries.map { it.name })
        assertEquals(app.dincharya.reminders.Missing.entries.map { it.name }.toSet(), Missing.entries.map { it.name }.toSet())
    }

    @Test
    fun `only Done and Later are worth a line, and an unasked laptop has no choice`() {
        val state = app.dincharya.reminders.RemindersState(
            app.dincharya.reminders.Channel.Both, Ring(reminder, at), 3, at, at,
            What.entries.map { Receipt(it.name, it, reminder, at) }, listOf(app.dincharya.reminders.Missing.BatteryLimited),
        )
        assertEquals(
            RemindersState(Channel.Both, "Dentist", at, 3, at, listOf(Unsent(true, "Dentist", at), Unsent(false, "Dentist", at)), setOf(Missing.BatteryLimited)),
            inWords(state),
        )
        assertNull(inWords(app.dincharya.reminders.RemindersState()).channel)
    }
}
