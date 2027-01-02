package app.dincharya.reminders

import app.dincharya.core.now
import app.dincharya.core.testClock
import app.dincharya.data.Action
import app.dincharya.data.ActionAnswer
import app.dincharya.data.ActionState
import app.dincharya.data.Calls
import app.dincharya.data.Loaded
import app.dincharya.data.Problem
import app.dincharya.data.Refusal
import app.dincharya.data.Sent
import java.time.Clock
import java.time.Duration
import java.time.OffsetDateTime
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.test.TestScope
import kotlinx.coroutines.test.advanceTimeBy
import kotlinx.coroutines.test.currentTime
import kotlinx.coroutines.test.runTest
import kotlinx.serialization.KSerializer
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonPrimitive
import kotlinx.serialization.json.put
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

private fun at(text: String) = OffsetDateTime.parse("2027-02-09T$text:00+05:30")
private fun reminder(id: String, due: String, event: String = "e$id") = Reminder(id, event, "Yoga $id", at(due).plusMinutes(15), at(due))

/** What survives the process is only [saved]. */
private class FakeDevice : Device {
    var saved: Book? = null
    var lacks = emptyList<Missing>()
    val alarms = sortedMapOf<String, OffsetDateTime>()
    val screen = mutableListOf<String>()
    val rang = mutableListOf<String>()
    var unchecked: OffsetDateTime? = null
    var overdue = 0
    var jobs = false to false
    override fun load() = saved
    override fun save(book: Book) { saved = book }
    override fun missing() = lacks
    override fun setAlarm(key: String, at: OffsetDateTime) { alarms[key] = at }
    override fun cancelAlarm(key: String) { alarms.remove(key) }
    override fun show(reminder: Reminder, uncheckedSince: OffsetDateTime?) { screen += reminder.id; rang += reminder.id; unchecked = uncheckedSince }
    override fun hide(reminderId: String) { screen -= reminderId }
    override fun hideAll() = screen.clear()
    override fun showOverdue(count: Int) { overdue += count }
    override fun plan(hourly: Boolean, soon: Boolean) { jobs = hourly to soon }
}

private class FakeLaptop : Calls {
    var feed = Feed(Channel.PhoneFirst, true)
    var away = false
    var slow = 0L
    var outcome = "stored"
    var state = ActionState.Done
    var silent = false                                               // review: only the reading is lost
    var unarmed = false                                              // review: only the confirmation of the alarms is lost
    var cut: Problem? = null                                         // review: for example after "Forget the token"
    val got = mutableListOf<Action>()
    val kinds get() = got.map { it.kind.removePrefix("reminder.") }
    override suspend fun <T> get(path: String, kind: KSerializer<T>, limitMillis: Long): Loaded<T> {
        cut?.let { return Loaded(problem = it) }
        if (silent) return Loaded(problem = Problem.NotReachable)
        delay(if (away) limitMillis else slow)
        @Suppress("UNCHECKED_CAST")
        return if (away) Loaded(problem = Problem.NotReachable) else Loaded(feed as T)
    }
    override suspend fun send(action: Action, limitMillis: Long) = perform(action, limitMillis)
    override suspend fun look(id: String, limitMillis: Long): Sent = error("not used")
    override suspend fun perform(action: Action, patienceMillis: Long): Sent {
        cut?.let { return Sent.NotSent(it) }
        if (away || unarmed && action.kind == "reminder.armed") return Sent.NotSent(Problem.NotReachable)
        got += action
        if (action.kind == "reminder.armed") feed = feed.copy(armed = action.fields.getValue("reminders").jsonArray.size)
        return Sent.Answered(ActionAnswer(action.id, action.kind, state, result = buildJsonObject { put("outcome", outcome) },
            refusal = if (state == ActionState.Refused) Refusal("not_executed", "") else null))
    }
}

@OptIn(ExperimentalCoroutinesApi::class)
class RemindersTest {
    private val device = FakeDevice()
    private val laptop = FakeLaptop()
    private lateinit var clock: Clock
    private fun fresh() = Reminders(device, laptop, clock)
    private fun TestScope.until(text: String) = advanceTimeBy(Duration.between(clock.now(), at(text)).toMillis())

    private fun day(start: suspend TestScope.() -> Unit) = runTest {
        clock = testClock("2027-02-09T07:00:00+05:30")
        start()
    }

    private fun phone(start: suspend TestScope.(Reminders) -> Unit) = day {
        laptop.feed = laptop.feed.copy(reminders = listOf(reminder("1", "07:15"), reminder("2", "08:00")))
        val reminders = fresh()
        reminders.choose(Channel.PhoneFirst)
        start(reminders)
    }

    private fun lastArmed() = laptop.got.last { it.kind == "reminder.armed" }.fields.getValue("reminders").jsonArray.map { it.jsonPrimitive.content }

    @Test
    fun `a phone that was never chosen asks nothing and sets nothing`() = day {
        fresh().refresh()
        fresh().restore()
        assertTrue(laptop.got.isEmpty() && device.alarms.isEmpty())
        assertEquals(false to false, device.jobs)
        assertTrue(fresh().state.value.missing.isEmpty())
    }

    @Test
    fun `choosing sets the alarms first and then confirms exactly them`() = phone { reminders ->
        assertEquals(listOf("channel", "armed"), laptop.kinds)
        assertEquals(mapOf("1" to at("07:15"), "2" to at("08:00")), device.alarms.toMap())
        assertEquals(listOf("1", "2"), lastArmed())
        assertEquals("1", reminders.state.value.next?.key)
        assertEquals(true to false, device.jobs)
        reminders.refresh()
        assertEquals("nothing new, nothing said", 2, laptop.got.size)
        until("13:30")
        reminders.refresh()
        assertEquals("after six hours again", 2, laptop.kinds.count { it == "armed" })
    }

    @Test
    fun `it rings once and the receipt goes out`() = phone { reminders ->
        until("07:15")
        reminders.ring()
        reminders.ring()
        fresh().ring()
        assertEquals(listOf("1"), device.rang)
        assertEquals(listOf("channel", "armed", "shown"), laptop.kinds)
        assertEquals(at("07:15"), OffsetDateTime.parse(laptop.got.last().fields.getValue("at").jsonPrimitive.content))
    }

    @Test
    fun `settled, cancelled or done in Telegram does not ring and leaves the screen`() = phone { reminders ->
        until("07:15")
        reminders.ring()
        laptop.feed = laptop.feed.copy(reminders = emptyList(), settled = listOf("1", "2"))
        until("08:00")
        reminders.ring()
        assertEquals(listOf("1"), device.rang)
        assertTrue(device.screen.isEmpty() && device.alarms.isEmpty())
    }

    @Test
    fun `sent by Telegram at the same moment, it still rings here`() = phone { reminders ->
        laptop.feed = laptop.feed.copy(channel = Channel.Both, reminders = listOf(reminder("2", "08:00")))
        until("07:15")
        reminders.ring()
        assertEquals(listOf("1"), device.rang)
    }

    @Test
    fun `without the laptop it rings after the short wait and keeps the receipts in order over a restart`() = phone { reminders ->
        laptop.away = true
        until("07:15")
        val before = currentTime
        reminders.ringDue()
        assertEquals(2_500, currentTime - before)
        assertNull("checked a quarter of an hour ago", device.unchecked)
        reminders.later(reminder("1", "07:15"), 60)
        assertEquals(true to true, device.jobs)
        val after = fresh()
        assertEquals(listOf(What.Shown, What.Later), after.state.value.unsent.map { it.what })
        until("08:20")
        after.ring()
        assertEquals("and says since when it knows nothing", at("07:00"), device.unchecked)
        val ids = device.saved!!.receipts.map { it.id }
        assertEquals(4, ids.size)
        laptop.away = false
        assertTrue(after.refresh())
        assertEquals(ids, laptop.got.drop(2).filter { it.kind != "reminder.armed" }.map { it.id })
    }

    @Test
    fun `an answer that stays open sends the same action again`() = phone { reminders ->
        until("07:15")
        laptop.state = ActionState.Waiting
        reminders.ring()
        assertFalse(reminders.refresh())
        laptop.state = ActionState.Done
        assertTrue(reminders.refresh())
        assertEquals(1, laptop.got.filter { it.kind == "reminder.shown" }.map { it.id }.toSet().size)
    }

    @Test
    fun `Later rings again once, names its press, and a newer one replaces it`() = phone { reminders ->
        until("07:15")
        reminders.ring()
        reminders.later(reminder("1", "07:15"), 60)
        reminders.later(reminder("1", "07:15"), 10)
        assertTrue(device.screen.isEmpty())
        val press = laptop.got.last()
        assertEquals(mapOf("2" to at("08:00"), press.id to at("07:25")), device.alarms.toMap())
        until("07:25")
        reminders.ring()
        reminders.ring()
        assertEquals(listOf("1", "1"), device.rang)
        assertEquals(press.id, laptop.got.last().fields.getValue("repeat").jsonPrimitive.content)
    }

    @Test
    fun `Done ends the waiting Later of the same event`() = phone { reminders ->
        until("07:15")
        reminders.ring()
        reminders.later(reminder("1", "07:15"), 10)
        reminders.done(reminder("1", "07:15"))
        assertEquals(setOf("2"), device.alarms.keys.toSet())
        assertEquals("done", laptop.kinds.last())
    }

    @Test
    fun `Later after Done in Telegram does not ring again`() = phone { reminders ->
        until("07:15")
        reminders.ring()
        laptop.outcome = "closed"
        reminders.later(reminder("1", "07:15"), 10)
        until("07:25")
        reminders.ring()
        assertEquals(listOf("1"), device.rang)
    }

    @Test
    fun `an unsent press is newer than what Telegram said before`() = phone { reminders ->
        until("07:15")
        reminders.ring()
        laptop.state = ActionState.Waiting
        reminders.later(reminder("1", "07:15"), 10)
        laptop.feed = laptop.feed.copy(settled = listOf("1"))
        until("07:25")
        reminders.ring()
        assertEquals(listOf("1", "1"), device.rang)
    }

    @Test
    fun `notifications off means no receipt, and Telegram is told not to wait`() = phone { reminders ->
        device.lacks = listOf(Missing.NoPermission)
        until("07:15")
        reminders.ring()
        assertTrue(device.rang.isEmpty())
        assertFalse("shown" in laptop.kinds)
        reminders.refresh()
        assertTrue(lastArmed().isEmpty())
        assertEquals(listOf(Missing.NoPermission), reminders.state.value.missing)
        val said = laptop.got.size
        reminders.refresh()
        assertEquals(said, laptop.got.size)
        device.lacks = emptyList()
        reminders.refresh()
        assertEquals(listOf("2"), lastArmed())
    }

    @Test
    fun `after a restart a fresh one rings, old ones are counted, both once, without the laptop`() = phone {
        laptop.away = true
        device.alarms.clear()
        until("08:30")
        repeat(2) {
            fresh().restore()
            assertEquals(listOf("2"), device.rang)
            assertEquals(1, device.overdue)
            assertEquals(listOf("2"), device.saved!!.receipts.map { it.reminder.id })
        }
    }

    @Test
    fun `after a restart before the due time the alarms are there again`() = phone {
        laptop.away = true
        device.alarms.clear()
        fresh().restore()
        assertEquals(setOf("1", "2"), device.alarms.keys.toSet())
    }

    @Test
    fun `another phone ends the alarms and the jobs`() = phone { reminders ->
        laptop.feed = Feed(Channel.PhoneFirst, thisPhone = false)
        reminders.refresh()
        assertTrue(device.alarms.isEmpty())
        assertEquals(false to false, device.jobs)
        assertEquals(listOf(Missing.OtherPhone), reminders.state.value.missing)
    }

    @Test
    fun `a choice that did not reach the laptop changes nothing`() = day {
        laptop.away = true
        val reminders = fresh()
        assertTrue(reminders.choose(Channel.PhoneFirst) is Sent.NotSent)
        assertEquals(Channel.Telegram, reminders.state.value.channel)
    }

    @Test
    fun `a moved reminder is replaced and the new one confirmed`() = phone { reminders ->
        laptop.feed = laptop.feed.copy(reminders = listOf(reminder("1", "07:15"), reminder("3", "09:00")))
        reminders.refresh()
        assertEquals(setOf("1", "3"), device.alarms.keys.toSet())
        assertEquals(listOf("1", "3"), lastArmed())
    }

    @Test
    fun `two alarms of one minute ring both, and a long refresh does not hold them up`() = phone { reminders ->
        laptop.feed = laptop.feed.copy(reminders = listOf(reminder("1", "07:15"), reminder("2", "07:15")))
        reminders.refresh()
        advanceTimeBy(Duration.between(clock.now(), at("07:15")).toMillis() - 2_000)
        laptop.slow = 9_000
        launch { reminders.refresh() }
        until("07:15")
        val before = currentTime
        reminders.ringDue()
        assertEquals(listOf("1", "2"), device.rang)
        assertTrue(currentTime - before <= 2_500)
    }

    @Test
    fun `a laptop that lost the list hears it again`() = phone { reminders ->
        laptop.feed = laptop.feed.copy(armed = 0)
        reminders.refresh()
        assertEquals(listOf("channel", "armed", "armed"), laptop.kinds)
    }

    // -- independent review --------------------------------------------------------------------------------------------

    @Test
    fun `Telegram only ends the alarms also when the next look is lost`() = phone { reminders ->
        laptop.silent = true
        assertTrue(reminders.choose(Channel.Telegram) is Sent.Answered)
        assertEquals(Channel.Telegram, reminders.state.value.channel)
        assertEquals(emptySet<String>(), device.alarms.keys.toSet())
        until("07:15")
        reminders.ring()
        assertEquals(emptyList<String>(), device.rang)
    }

    @Test
    fun `switching to Telegram removes visible reminders and a delayed Later cannot rearm them`() = phone { reminders ->
        until("07:15")
        reminders.ring()
        assertEquals(listOf("1"), device.screen)
        laptop.silent = true
        reminders.choose(Channel.Telegram)
        assertTrue(device.screen.isEmpty())
        reminders.later(reminder("1", "07:15"), 10)
        assertTrue(device.alarms.isEmpty())
        assertEquals(false to false, device.jobs)
        assertEquals(listOf("channel", "armed", "shown", "channel"), laptop.kinds)
    }

    @Test
    fun `a delayed notification press cannot bring back data after forgetting the token`() = phone { reminders ->
        until("07:15")
        reminders.ring()
        reminders.clear(receiptsToo = true)
        laptop.cut = Problem.NotConnected
        reminders.later(reminder("1", "07:15"), 10)
        reminders.done(reminder("1", "07:15"))
        assertTrue(device.alarms.isEmpty() && device.saved!!.receipts.isEmpty() && titles().isEmpty())
    }

    @Test
    fun `after the token is forgotten no titles stay and nothing rings for days`() = phone { reminders ->
        laptop.cut = Problem.NotConnected
        reminders.refresh(always = true)
        until("07:15")
        reminders.ring()
        assertEquals(emptyList<String>(), device.rang)
        assertTrue(device.saved!!.reminders.isEmpty())
    }

    @Test
    fun `a confirmation that is open is asked for again by the job`() = phone { reminders ->
        laptop.feed = laptop.feed.copy(reminders = listOf(reminder("3", "09:00")))
        laptop.unarmed = true
        val finished = reminders.refresh()                               // ReminderJob: jobFinished(params, wantsReschedule = !finished)
        assertEquals("something is still to be said", true, device.jobs.second)
        assertFalse("the job calls itself finished, and plan() leaves the running one as it is", finished)
    }

    // -- the token or the saved data goes ------------------------------------------------------------------------------

    private fun titles() = device.saved!!.run { reminders + again.map { it.reminder } + receipts.map { it.reminder } }.map { it.title }.filter { it != "" }

    @Test
    fun `before the token goes Telegram takes over and what waits is sent, then nothing is left`() = phone { reminders ->
        laptop.away = true
        until("07:15")
        reminders.ring()
        reminders.later(reminder("1", "07:15"), 10)
        assertEquals("for the question", 2, reminders.state.value.unsent.size)
        laptop.away = false
        laptop.got.clear()
        reminders.leaving()
        assertEquals(listOf("armed", "shown", "later"), laptop.kinds)
        assertEquals(emptyList<String>(), lastArmed())
        reminders.clear(receiptsToo = true)
        laptop.cut = Problem.NotConnected
        assertTrue(device.alarms.isEmpty() && device.screen.isEmpty() && titles().isEmpty())
        assertTrue(reminders.state.value.stopped)
        assertTrue("trying again cannot help", reminders.refresh())
        assertEquals(true to false, device.jobs)
        laptop.cut = null
        reminders.refresh()
        assertEquals("a new token brings them back", setOf("2"), device.alarms.keys.toSet())
        assertFalse(reminders.state.value.stopped)
    }

    @Test
    fun `without the laptop forgetting takes some seconds and drops what waits`() = phone { reminders ->
        laptop.away = true
        until("07:15")
        reminders.ring()
        val before = currentTime
        reminders.leaving()
        reminders.clear(receiptsToo = true)
        assertTrue(currentTime - before <= 4_000)
        assertTrue(device.saved!!.receipts.isEmpty() && device.alarms.isEmpty() && device.screen.isEmpty())
    }

    @Test
    fun `deleted data leaves no title, loses no receipt and comes back at once`() = phone { reminders ->
        laptop.away = true
        until("07:15")
        reminders.ring()
        reminders.clear(receiptsToo = false)
        assertTrue(titles().isEmpty() && device.alarms.isEmpty() && device.screen.isEmpty())
        laptop.away = false
        reminders.refresh()
        assertEquals(listOf("shown", "armed"), laptop.kinds.takeLast(2))
        assertEquals(setOf("2"), device.alarms.keys.toSet())
        reminders.ring()
        assertEquals("what rang does not ring again", listOf("1"), device.rang)
    }

    @Test
    fun `an answer that was asked for before the clearing brings nothing back`() = phone { reminders ->
        laptop.slow = 3_000
        launch { reminders.refresh() }
        advanceTimeBy(1_000)
        reminders.clear(receiptsToo = true)
        advanceTimeBy(20_000)
        assertTrue(titles().isEmpty() && device.alarms.isEmpty() && device.saved!!.confirmed.isEmpty())
    }
}
