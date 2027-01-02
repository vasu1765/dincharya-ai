package app.dincharya.data

import android.content.Context
import androidx.test.core.app.ApplicationProvider
import app.dincharya.core.testClock
import java.io.IOException
import java.net.ConnectException
import java.net.SocketTimeoutException
import java.net.UnknownHostException
import java.time.OffsetDateTime
import javax.net.ssl.SSLHandshakeException
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.cancelAndJoin
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.toList
import kotlinx.coroutines.launch
import kotlinx.coroutines.test.StandardTestDispatcher
import kotlinx.coroutines.test.TestScope
import kotlinx.coroutines.test.advanceTimeBy
import kotlinx.coroutines.test.runCurrent
import kotlinx.coroutines.test.runTest
import kotlinx.serialization.json.JsonObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner

private const val MORNING = "2027-02-09T07:05:00+05:30"
private const val HOME = "https://laptop.example"

private class FakeNetwork : PhoneNetwork {
    override val changes = MutableStateFlow("wifi")
    override fun online() = changes.value.isNotEmpty()
}

/** Loss and return of the laptop: what the screen says, how often the phone asks, and when it stops. */
@OptIn(ExperimentalCoroutinesApi::class)
@RunWith(RobolectricTestRunner::class)
class LinkTest {
    private val app = ApplicationProvider.getApplicationContext<Context>()
    private val wire = ExampleWire()
    private val network = FakeNetwork()
    private val away = SocketTimeoutException("x")

    private fun TestScope.laptop(address: String = HOME, token: String? = "invented", way: Wire = wire): Laptop {
        val keys = ConnectionStore(app) { testKey() }
        if (token != null) keys.save(address, token)
        return Laptop(AnswerStore(app), keys, backgroundScope, testClock(MORNING), StandardTestDispatcher(testScheduler), { true }, network) { way }
    }

    private fun TestScope.open(laptop: Laptop): Pair<MutableList<Loaded<Learning>>, kotlinx.coroutines.Job> {
        val seen = mutableListOf<Loaded<Learning>>()
        val job = backgroundScope.launch { laptop.learning().toList(seen) }
        runCurrent()
        return seen to job
    }

    @Test
    fun `each trouble has its own name`() {
        fun state(error: IOException, online: Boolean = true, local: Boolean = false) = linkOf(error, online, local)
        assertEquals(LinkState.PhoneOffline, state(UnknownHostException("x"), online = false))
        assertEquals(LinkState.PhoneOffline, state(NeverLeft(UnknownHostException("x")), online = false))
        assertEquals(LinkState.LaptopAway, state(UnknownHostException("x")))
        assertEquals(LinkState.LaptopAway, state(away))
        assertEquals(LinkState.LaptopAway, state(ConnectException("no route to host")))
        assertEquals(LinkState.ServiceAway, state(ConnectException("Connection refused"), online = false, local = true))
        assertEquals(LinkState.ServiceAway, state(ApiError(502)))
        assertEquals(LinkState.CertificateRefused, state(NeverLeft(SSLHandshakeException("x"))))
        assertEquals(LinkState.TokenRefused, state(ApiError(401, "unauthorized")))
        assertEquals(LinkState.DatabaseAway, state(ApiError(503, "database_unavailable")))
        assertEquals(LinkState.NotReady, state(ApiError(503, "not_ready")))
        for (other in listOf(ApiError(404, "not_found"), ApiError(503, "bot_off"), ApiError(503, "calendar_unavailable"), ApiError(500, "internal")))
            assertEquals(LinkState.Connected, state(other))
    }

    @Test
    fun `from the start to an answer, without a token, and with a refused one`() = runTest {
        val laptop = laptop()
        runCurrent()
        assertEquals(Link(LinkState.Trying), laptop.link.value)
        open(laptop)
        assertEquals(Link(LinkState.Connected, lastGood = OffsetDateTime.parse(MORNING)), laptop.link.value)
        wire.failure = ApiError(401, "unauthorized")
        laptop.refresh()
        runCurrent()
        assertEquals(LinkState.TokenRefused, laptop.link.value.state)
        assertEquals(OffsetDateTime.parse(MORNING), laptop.link.value.lastGood)
        val asked = wire.asked.size
        advanceTimeBy(100_000)
        assertEquals("a refused token is not tried again and again", asked, wire.asked.size)
        laptop.forgetToken()
        assertEquals(Link(LinkState.NotSet), laptop.link.value)
    }

    @Test
    fun `it looks with growing pauses, and every open screen is fresh after the return`() = runTest {
        val laptop = laptop()
        val (seen) = open(laptop)
        val (other) = open(laptop)
        wire.failure = away
        laptop.refresh()
        runCurrent()
        assertEquals(LinkState.LaptopAway, laptop.link.value.state)
        assertTrue(seen.last().saved && other.last().saved)
        wire.asked.clear()
        advanceTimeBy(600_000)
        assertEquals(setOf("health"), wire.asked.toSet())
        assertTrue("${wire.asked.size}", wire.asked.size in 14..16)      // 1, 2, 5, 10, 20, 40, and then each minute
        wire.failure = null
        advanceTimeBy(61_000)
        assertEquals(LinkState.Connected, laptop.link.value.state)
        for (screen in listOf(seen, other)) assertEquals(Loaded(screen.last().data, screen.last().asOf), screen.last())
    }

    @Test
    fun `a new network is tried at once`() = runTest {
        val laptop = laptop()
        val (seen) = open(laptop)
        network.changes.value = ""
        wire.failure = NeverLeft(UnknownHostException("x"))
        runCurrent()
        assertEquals(LinkState.PhoneOffline, laptop.link.value.state)
        advanceTimeBy(400_000)
        assertNotNull(seen.last().data)
        wire.failure = null
        val before = wire.asked.size
        network.changes.value = "mobile"
        runCurrent()
        assertEquals(LinkState.Connected, laptop.link.value.state)
        assertTrue(wire.asked.size > before)
        assertNull(seen.last().problem)
    }

    @Test
    fun `the database comes back`() = runTest {
        val laptop = laptop()
        val (seen) = open(laptop)
        wire.failure = ApiError(503, "database_unavailable")
        laptop.refresh()
        runCurrent()
        assertEquals(LinkState.DatabaseAway to Problem.DatabaseAway, laptop.link.value.state to seen.last().problem)
        wire.failure = null
        wire.changed["health"] = example("health").replace(Regex("\"database\": ?\"ok\""), "\"database\":\"unavailable\"")
        advanceTimeBy(10_000)
        assertEquals("the service answers, its database does not", LinkState.DatabaseAway, laptop.link.value.state)
        wire.changed.clear()
        advanceTimeBy(30_000)
        assertEquals(LinkState.Connected to null, laptop.link.value.state to seen.last().problem)
    }

    @Test
    fun `nothing is asked while no screen is open, and the next look is at once`() = runTest {
        val laptop = laptop()
        val (_, job) = open(laptop)
        wire.failure = away
        laptop.refresh()
        runCurrent()
        job.cancelAndJoin()
        runCurrent()
        val asked = wire.asked.size
        network.changes.value = "mobile"
        advanceTimeBy(3_600_000)
        assertEquals(asked, wire.asked.size)
        wire.failure = null
        val (seen) = open(laptop)
        assertEquals(LinkState.Connected to null, laptop.link.value.state to seen.last().problem)
    }

    // -- actions -------------------------------------------------------------------------------------------------------

    /** What `v1/actions` gives, one after the other. */
    private class Inbox(vararg answers: Any) : Wire {
        private val left = answers.toMutableList()
        val asked = mutableListOf<String>()
        private suspend fun next(what: String): String {
            asked += what
            return when (val answer = left.removeAt(0)) {
                is IOException -> throw answer
                is Long -> { delay(answer); "late" }
                else -> """{"as_of":"$MORNING","today":"2027-02-09","data":{"id":"a1","kind":"x","state":"$answer","result":{"type":"preview"},"refusal":null,"closed":null}}"""
            }
        }
        override suspend fun get(path: String) = next("GET $path")
        override suspend fun ask(question: String) = error("not here")
        override suspend fun act(action: Action) = next("POST ${action.id}")
    }

    private val action = Action("a1", "x", JsonObject(emptyMap()))
    private val Sent.state get() = (this as Sent.Answered).answer.state

    @Test
    fun `an action is sent once and followed until it is done`() = runTest {
        val inbox = Inbox("waiting", "waiting", away, ApiError(503, "database_unavailable"), "done")
        assertEquals(ActionState.Done, laptop(way = inbox).perform(action).state)
        assertEquals(listOf("POST a1") + List(4) { "GET actions/a1" }, inbox.asked)
    }

    @Test
    fun `a lost answer is looked for, never sent again`() = runTest {
        val kept = Inbox(away, away, "done")
        assertEquals(ActionState.Done, laptop(way = kept).perform(action).state)
        assertEquals(1, kept.asked.count { it.startsWith("POST") })
        val lost = Inbox(away, ApiError(404, "not_found"))
        assertEquals(Problem.NotFound, (laptop(way = lost).perform(action) as Sent.NotSent).problem)
        assertEquals(2, lost.asked.size)
        val gone = Inbox(*Array(100) { away })
        assertEquals(Sent.Unknown(Problem.NotReachable), laptop(way = gone).perform(action))
        assertEquals(1, gone.asked.count { it.startsWith("POST") })
    }

    @Test
    fun `what never left or was refused is said at once`() = runTest {
        for ((error, sent) in listOf(
            NeverLeft(away) to Sent.NotSent(Problem.NotReachable),
            ApiError(422, "invalid_parameter", "title is missing") to Sent.NotSent(Problem.Unexpected, "invalid_parameter", "title is missing"),
            ApiError(503, "not_ready", "x") to Sent.NotSent(Problem.NotReady, "not_ready", "x"),
            ApiError(503, "bot_off", "x") to Sent.NotSent(Problem.BotOff, "bot_off", "x"),
        )) {
            val inbox = Inbox(error)
            assertEquals(sent, laptop(way = inbox).perform(action))
            assertEquals(1, inbox.asked.size)
        }
        assertEquals(Sent.NotSent(Problem.NotConnected), laptop(token = null).also { it.forgetToken() }.send(action))
    }

    @Test
    fun `Tailscale answers for a service that does not run, and nobody knows whether it got the action`() = runTest {
        for (status in listOf(502, 504)) assertEquals(Sent.Unknown(Problem.ServiceAway), laptop(way = Inbox(ApiError(status))).send(action))
        assertEquals(Sent.Unknown(Problem.ServiceAway), laptop(way = Inbox(ApiError(502))).look(action.id))
    }

    @Test
    fun `a receiver has its limit, for an action and for a read`() = runTest {
        val laptop = laptop(way = Inbox(60_000L, 60_000L, "done"))
        val start = testScheduler.currentTime
        assertEquals(Sent.Unknown(Problem.NotReachable), laptop.send(action, 2_500))
        assertEquals(Problem.NotReachable, laptop.get("reminders?phone=p", Health.serializer(), 2_500).problem)
        assertEquals(5_000, testScheduler.currentTime - start)
        assertEquals(ActionState.Done, laptop.look("a1", 2_500).state)
        assertEquals(LinkState.Connected, laptop.link.value.state)
        assertNull("no copy", AnswerStore(app).newest())
    }

    // -- pairing -------------------------------------------------------------------------------------------------------

    @Test
    fun `only a whole link of the laptop is a pairing`() {
        val token = "aB3_-".repeat(8)
        val good = pairingOf("dincharya://connect?address=https%3A%2F%2Flaptop.example&token=$token")!!
        assertEquals(HOME to token, good.address to good.token)
        assertFalse("$good".contains(token))
        for (bad in listOf(null, "", "dincharya:connect", "dincharya://other?address=$HOME&token=$token", "dincharya://connect", "dincharya://connect?address=$HOME",
            "dincharya://connect?address=$HOME&token=short", "dincharya://connect?token=$token", "dincharya://connect?address=$HOME&token=${token}%20x"))
            assertNull("$bad", pairingOf(bad))
    }
}
