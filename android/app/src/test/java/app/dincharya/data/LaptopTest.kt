package app.dincharya.data

import android.content.Context
import androidx.test.core.app.ApplicationProvider
import app.dincharya.core.testClock
import java.io.IOException
import java.time.Duration
import java.time.LocalDate
import java.time.OffsetDateTime
import java.time.YearMonth
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.flow.toList
import kotlinx.coroutines.launch
import kotlinx.coroutines.test.StandardTestDispatcher
import kotlinx.coroutines.test.TestScope
import kotlinx.coroutines.test.advanceTimeBy
import kotlinx.coroutines.test.runCurrent
import kotlinx.coroutines.test.runTest
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.shadows.ShadowLog

private const val MORNING = "2027-02-09T07:05:00+05:30"

/** The laptop with its example files, for any test that needs the real Repository. */
internal class ExampleWire : Wire {
    var failure: IOException? = null
    val changed = mutableMapOf<String, String>()
    val asked = mutableListOf<String>()
    var gate: CompletableDeferred<Unit>? = null
    var gated = ""                                                   // only paths that begin so wait at the gate

    override suspend fun get(path: String): String = answer(path, path.substringBefore('?').replace("panchang/", "panchang-").let {
        when {
            it == "agenda" -> "agenda.month"
            it == "schedules" -> "schedules.all"
            path.endsWith("month=2027-02") -> "panchang-month.uncertain"
            else -> it.replace("learning/goals/x", "learning-goal").replace("routines/x", "routine")
        }
    })

    override suspend fun ask(question: String): String = answer("ask:$question", "ask.answer")
    override suspend fun act(action: Action): String = throw IOException("not here")

    private suspend fun answer(path: String, file: String): String {
        asked += path
        if (path.startsWith(gated)) gate?.await()
        failure?.let { throw it }
        return changed[path] ?: example(file)
    }
}

@OptIn(ExperimentalCoroutinesApi::class)
@RunWith(RobolectricTestRunner::class)
class LaptopTest {
    private val app = ApplicationProvider.getApplicationContext<Context>()
    private val wire = ExampleWire()
    private val day = LocalDate.parse("2027-02-09")
    private val away = IOException("away")

    private fun keys() = ConnectionStore(app) { testKey() }

    /** As after a start of the app: a new object with what is on the phone. */
    private fun TestScope.laptop(start: String = MORNING, token: String? = "invented"): Laptop {
        if (token != null) keys().save(USUAL_ADDRESS, token)
        return Laptop(AnswerStore(app), keys(), backgroundScope, testClock(start), StandardTestDispatcher(testScheduler), { true }) { wire }
    }

    /** What a screen got so far; it goes on collecting. */
    private fun <T> TestScope.screen(flow: Flow<Loaded<T>>): MutableList<Loaded<T>> {
        val seen = mutableListOf<Loaded<T>>()
        backgroundScope.launch { flow.toList(seen) }
        runCurrent()
        return seen
    }

    @Test
    fun `every call reads its path`() = runTest {
        val laptop = laptop()
        with(laptop) {
            val all = listOf(
                today(), health(), agenda(day), schedules(), yesterday(), panchangDay(day), panchangMonth(YearMonth.of(2027, 3)),
                festivals(), learning(), learningGoal("x"), routines(), routine("x"), bills(), reflection(), settings(),
            )
            for (flow in all) flow.first { !it.loading }.let { assertNull(it.problem); assertNotNull(it.data); assertFalse(it.saved) }
        }
        assertTrue(
            wire.asked.containsAll(
                listOf(
                    "dashboard", "health", "agenda?from=2027-02-09&to=2027-02-09", "schedules?state=all", "yesterday",
                    "panchang/day?date=2027-02-09", "panchang/month?month=2027-03", "festivals", "learning", "learning/goals/x",
                    "routines", "routines/x", "bills", "reflection", "settings",
                ),
            ),
        )
    }

    @Test
    fun `the saved answer comes first, then the fresh one replaces it`() = runTest {
        screen(laptop().learning())
        wire.changed["learning"] = example("learning.empty")
        val seen = screen(laptop().learning())
        assertEquals(listOf(true to true, false to false), seen.map { it.saved to it.loading })
        assertEquals(listOf(3, 0), seen.map { it.data!!.goals.size })
    }

    @Test
    fun `offline keeps the saved answer with its time, whatever the trouble`() = runTest {
        screen(laptop().bills())
        val troubles = listOf(
            away to Problem.NotReachable, ApiError(401, "unauthorized") to Problem.TokenRefused, ApiError(404, "not_found") to Problem.NotFound,
            ApiError(503, "database_unavailable") to Problem.DatabaseAway, ApiError(503, "not_ready") to Problem.NotReady,
            ApiError(503, "calendar_unavailable") to Problem.CalendarAway, ApiError(500, "internal") to Problem.Unexpected,
            ApiError(503) to Problem.Unexpected,
        )
        for ((error, problem) in troubles) {
            wire.failure = error
            val last = screen(laptop().bills()).last()
            assertEquals(problem, last.problem)
            assertTrue(last.saved && !last.loading && last.data!!.open.isNotEmpty())
            assertEquals(OffsetDateTime.parse(MORNING), last.asOf)
        }
        wire.failure = null
        for (broken in listOf("", "{", "<html>", """{"as_of":"x"}""", example("learning"))) {
            wire.changed["bills"] = broken
            val last = screen(laptop().bills()).last()
            assertEquals(Problem.Unexpected, last.problem)
            assertEquals(1, last.data!!.open.size)
        }
    }

    @Test
    fun `nothing saved and no laptop is a problem, not an empty list`() = runTest {
        wire.failure = away
        val seen = screen(laptop().agenda(day))
        assertEquals(listOf<Loaded<Agenda>>(Loaded(loading = true), Loaded(problem = Problem.NotReachable)), seen)
    }

    @Test
    fun `a screen that comes back asks again only after 60 seconds`() = runTest {
        val laptop = laptop()
        suspend fun look() = laptop.learning().first { !it.loading }
        look()
        advanceTimeBy(Duration.ofSeconds(60).toMillis())
        assertFalse(look().saved)
        assertEquals(1, wire.asked.size)
        advanceTimeBy(1000)
        look()
        assertEquals(2, wire.asked.size)
    }

    @Test
    fun `after refresh a screen that is opened later asks too`() = runTest {
        val laptop = laptop()
        suspend fun look() = laptop.learning().first { !it.loading }
        look()
        laptop.refresh()                                             // a saved change, while nobody looks at this path
        look()
        assertEquals(2, wire.asked.size)
    }

    @Test
    fun `an answer that was under way at the change is not taken for fresh`() = runTest {
        val laptop = laptop()
        val gate = CompletableDeferred<Unit>().also { wire.gate = it }
        wire.gated = "agenda"
        val job = backgroundScope.launch { laptop.today().collect {} }                    // it also fetches the days ahead, by itself
        runCurrent()
        job.cancel()
        laptop.refresh()
        gate.complete(Unit)
        runCurrent()
        fun asked() = wire.asked.count { it.startsWith("agenda") }
        assertEquals(1, asked())
        laptop.agenda(LocalDate.parse("2027-02-08"), LocalDate.parse("2027-02-16")).first { !it.loading }
        assertEquals(2, asked())
    }

    @Test
    fun `refresh asks once more, and a screen recovers by itself`() = runTest {
        val laptop = laptop()
        val seen = screen(laptop.learning())
        laptop.refresh()
        runCurrent()
        assertEquals(2, wire.asked.size)
        wire.failure = away
        laptop.refresh()
        runCurrent()
        assertEquals(Problem.NotReachable, seen.last().problem)
        val before = seen.size
        advanceTimeBy(61_000)
        assertEquals(2 + 1, wire.asked.count { it == "learning" })     // only one small question looks for the laptop
        assertEquals(before, seen.size)
        wire.failure = null
        advanceTimeBy(60_000)
        assertNull(seen.last().problem)
        assertFalse(seen.last().saved)
        val asked = wire.asked.size
        val shown = seen.size
        advanceTimeBy(600_000)
        assertEquals(List(5) { "learning" }, wire.asked.drop(asked))   // every two minutes, and nothing on the screen moves
        assertEquals(shown, seen.size)
    }

    @Test
    fun `after midnight without a connection Today has the saved list of the new day`() = runTest {
        val laptop = laptop("2027-02-09T23:50:00+05:30")
        val seen = screen(laptop.today())
        assertEquals(day, seen.last().data!!.date)
        wire.failure = away
        advanceTimeBy(Duration.ofMinutes(11).toMillis())
        val now = seen.last()
        val next = day.plusDays(1)
        assertEquals(next, now.data!!.date)
        assertTrue(now.saved)
        assertEquals(Problem.NotReachable, now.problem)
        assertTrue(now.data!!.appointments!!.isNotEmpty())
        assertTrue(now.data!!.appointments!!.all { it.starts.toLocalDate() == next || it.ends!!.toLocalDate() == next })
        assertNotNull(now.data!!.panchang!!.tithiAtSunrise)
        assertNull(now.data!!.panchang!!.changes)
        assertTrue(seen.none { it.data?.date == next && it.data!!.appointments?.any { one -> one.id == "731" } == true })
    }

    @Test
    fun `Today without any list of the new day says so`() = runTest {
        screen(laptop().today())
        wire.failure = away
        val later = screen(laptop("2027-03-20T08:00:00+05:30").today()).last()
        assertNull(later.data!!.appointments)
        assertEquals(LocalDate.parse("2027-03-20"), later.data!!.date)
        assertTrue(later.data!!.bills.coming.isEmpty())
        assertEquals(3, later.data!!.bills.open.size)
    }

    @Test
    fun `yesterday's answer about yesterday is not shown on the next day`() = runTest {
        screen(laptop().yesterday())
        wire.failure = away
        val later = screen(laptop("2027-02-10T00:00:30+05:30").yesterday()).last()
        assertNull(later.data)
        assertEquals(Problem.NotReachable, later.problem)
    }

    @Test
    fun `a day and a week come out of the saved days, a longer time does not`() = runTest {
        screen(laptop().today())                     // also saves 8 to 16 February, and February and March
        wire.failure = away
        val laptop = laptop()
        assertTrue(wire.asked.contains("agenda?from=2027-02-08&to=2027-02-16"))
        // the example answer names a longer range than was asked; the path counts
        assertTrue(screen(laptop.agenda(day, day.plusDays(7))).last().data!!.appointments.isNotEmpty())
        assertEquals(3, screen(laptop.agenda(day)).last().data!!.appointments.size)
        assertNull(screen(laptop.agenda(day, day.plusDays(8))).last().data)
        val sky = screen(laptop.panchangDay(LocalDate.parse("2027-03-06"))).last().data!!
        assertEquals("Maha Shivaratri", sky.festivals.single().name)
        assertNull(sky.month)
        assertNull(sky.changes)
        assertNotNull(screen(laptop.panchangMonth(YearMonth.of(2027, 2))).last().data)
    }

    @Test
    fun `the moons are asked once a day, old answers go after 60 days`() = runTest {
        val laptop = laptop()
        screen(laptop.today())
        laptop.refresh()
        runCurrent()
        assertEquals(2, wire.asked.count { it == "dashboard" })
        assertEquals(1, wire.asked.count { it == "panchang/month?month=2027-02" })
        screen(laptop("2027-04-20T08:00:00+05:30").today())
        assertNull(AnswerStore(app).load("panchang/month?month=2027-02"))
    }

    @Test
    fun `answers saved by another version of the app stay or are asked again`() = runTest {
        val store = AnswerStore(app)
        val clock = testClock(MORNING)
        store.save("learning", example("learning").replaceFirst("\"goals\"", "\"later\":1,\"goals\""), clock.instant())
        store.save("bills", example("bills").replaceFirst("\"coming\"", "\"before\""), clock.instant())
        wire.failure = away
        val laptop = laptop()
        assertEquals(3, screen(laptop.learning()).last().data!!.goals.size)
        assertEquals(Loaded<Bills>(problem = Problem.NotReachable), screen(laptop.bills()).last())
    }

    @Test
    fun `a question is sent once and kept only in memory`() = runTest {
        val laptop = laptop()
        val reply = laptop.ask("What is on today?")
        assertEquals(ReplyKind.Answer, reply.data!!.kind)
        assertEquals("What is on today?", laptop.conversation.value.single().question)
        wire.failure = away
        assertEquals(Problem.NotReachable, laptop.ask("Which bills are open?").problem)
        advanceTimeBy(600_000)
        assertEquals(listOf("ask:What is on today?", "ask:Which bills are open?"), wire.asked)
        assertEquals(1, laptop.conversation.value.size)
        assertNull(AnswerStore(app).newest())
        assertTrue(laptop().conversation.value.isEmpty())
    }

    @Test
    fun `delete saved data keeps the token, another token deletes the data`() = runTest {
        val laptop = laptop()
        suspend fun fill() { laptop.learning().first { !it.loading }; laptop.ask("x") }
        fun empty() = AnswerStore(app).newest() == null && laptop.conversation.value.isEmpty() && laptop.lastSaved.value == null
        fill()
        assertNotNull(laptop.lastSaved.value)
        laptop.deleteSavedData()
        assertTrue(empty())
        assertEquals("invented", keys().token())
        fill()
        assertNull(laptop.connect(USUAL_ADDRESS))                    // the same one
        assertFalse(empty())
        assertNull(laptop.connect(USUAL_ADDRESS, " other "))
        assertTrue(empty())
        assertEquals("other", keys().token())
        fill()
        laptop.forgetToken()
        runCurrent()
        assertTrue(empty())
        assertEquals(ConnectionState(USUAL_ADDRESS, hasToken = false), laptop.state.value)
        assertEquals(Problem.NotConnected, screen(laptop.learning()).last().problem)
        assertEquals(Problem.NotConnected, laptop.ask("x").problem)
    }

    @Test
    fun `the reminders go with the token and the saved data, and are told while the token still counts`() = runTest {
        keys().save(USUAL_ADDRESS, "invented")
        val heard = mutableListOf<String>()
        val copies = object : Copies {
            override suspend fun leaving() { heard += "leaving, token ${keys().token()}" }
            override suspend fun clear(receiptsToo: Boolean) { heard += "clear $receiptsToo, token ${keys().token()}" }
            override fun lookAgain() { heard += "look" }
        }
        val laptop = Laptop(AnswerStore(app), keys(), backgroundScope, testClock(MORNING), StandardTestDispatcher(testScheduler), { true }, copies = { copies }) { wire }
        laptop.deleteSavedData()
        laptop.connect(USUAL_ADDRESS)
        laptop.connect(USUAL_ADDRESS, "other")
        laptop.forgetToken()
        laptop.connect(USUAL_ADDRESS, "third")
        assertEquals(
            listOf("clear false, token invented", "look", "look", "clear false, token other", "look", "leaving, token other", "clear true, token null", "look"),
            heard,
        )
    }

    @Test
    fun `an answer that arrives after the deletion is not saved`() = runTest {
        val laptop = laptop()
        val gate = CompletableDeferred<Unit>().also { wire.gate = it }
        val answer = backgroundScope.launch { laptop.ask("x") }
        runCurrent()
        laptop.deleteSavedData()
        gate.complete(Unit)
        answer.join()
        assertTrue(laptop.conversation.value.isEmpty())
    }

    @Test
    fun `an open screen asks again after a new connection`() = runTest {
        val laptop = laptop(token = null)
        val seen = screen(laptop.learning())
        assertEquals(Problem.NotConnected, seen.last().problem)
        assertEquals(Problem.NotConnected, laptop.connect(USUAL_ADDRESS))
        assertEquals(Problem.BadAddress, laptop.connect("http://192.168.1.5", "other"))
        assertEquals(Problem.TokenRefused, laptop.connect(USUAL_ADDRESS, "o ther"))
        assertEquals("1.0", laptop.test(USUAL_ADDRESS, "other").data!!.api)
        assertNull(keys().token())
        assertNull(laptop.connect(USUAL_ADDRESS, "other"))
        runCurrent()
        assertNotNull(seen.last().data)
    }

    @Test
    fun `nothing of it is in the log`() = runTest {
        val laptop = laptop()
        screen(laptop.today())
        laptop.ask("Where is my passport?")
        wire.changed["learning"] = "{\"title\":\"passport\"}"
        screen(laptop.learning())
        assertTrue(ShadowLog.getLogs().none { log -> listOf("invented", "passport", "Yoga").any { it in "${log.msg} ${log.throwable}" } })
    }
}
