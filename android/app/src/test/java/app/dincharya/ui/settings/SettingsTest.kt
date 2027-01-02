package app.dincharya.ui.settings

import android.content.Context
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.semantics.SemanticsProperties
import androidx.compose.ui.semantics.getOrNull
import androidx.compose.ui.test.SemanticsMatcher
import androidx.compose.ui.test.hasSetTextAction
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.performSemanticsAction
import androidx.compose.ui.test.performTextInput
import androidx.compose.ui.test.performTextReplacement
import androidx.test.core.app.ApplicationProvider
import app.dincharya.core.now
import app.dincharya.data.Action
import app.dincharya.data.AnswerStore
import app.dincharya.data.AppData
import app.dincharya.data.Appearance
import app.dincharya.data.Bot
import app.dincharya.data.ConnectionStore
import app.dincharya.data.Connections
import app.dincharya.data.FakeConnections
import app.dincharya.data.FakePhoneChoices
import app.dincharya.data.FakeRepository
import app.dincharya.data.Laptop
import app.dincharya.data.Link
import app.dincharya.data.LinkState
import app.dincharya.data.Problem
import app.dincharya.data.Repository
import app.dincharya.data.TelegramLook
import app.dincharya.data.TelegramState
import app.dincharya.data.USUAL_ADDRESS
import app.dincharya.data.Wire
import app.dincharya.data.example
import app.dincharya.data.exampleClock
import app.dincharya.data.testKey
import app.dincharya.ui.Routes
import app.dincharya.ui.areas.ScreenTest
import java.io.IOException
import java.time.Clock
import java.time.Duration
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.flow.map
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class SettingsTest : ScreenTest() {
    @Test
    fun `everything works, and how it is set`() {
        show { SettingsScreen(data(), way) }
        fact("Laptop", "Connected")
        fact("Last read", "7:05 AM")
        fact("Token", "saved on this phone")
        fact("Bot", "running")
        fact("Waiting to be sent", "0")
        fact("May not have arrived", "0 in 7 days")
        fact("Last backup", "Tue, 9 Feb, 3:31 AM")
        fact("Approval ends", "Wed, 10 Mar")
        fact("Language", "Hinglish")
        fact("Lunar months", "Purnimanta")
        fact("Usual reminders", "15 min before, at start")
        fact("Morning message", "7:00 AM")
        fact("Parts on", "Learning, Routines, Bills, Reflection")
        says("For this phone and for Telegram. Usual reminders and length count for new schedules only.")
        silent("Without a renewal", "Offline")
        press("Connect again")
        press("All details")
        assertEquals(listOf(Routes.CONNECTION, Routes.STATUS), way.opened)
    }

    @Test
    fun `a stopped bot and the end of the approval are named`() {
        show { SettingsScreen(data("health.trouble", "settings.defaults"), way) }
        fact("Bot", "stopped")
        fact("May not have arrived", "1 in 7 days")
        fact("Approval ends", "Fri, 12 Feb · in 3 days")
        says("Without a renewal the bot stops. Run renew on the laptop.")
        fact("Lunar months", "not chosen")
        fact("Parts on", "none")
        show { SettingsScreen(data(FakeRepository("health.trouble"), clock = Clock.offset(exampleClock, Duration.ofDays(5))), way) }
        fact("Approval ends", "ended Fri, 12 Feb, 12:00 PM")
    }

    @Test
    fun `offline, the blocks of the phone still work`() {
        val choices = FakePhoneChoices()
        show { SettingsScreen(data(FakeRepository(saved = true, problem = Problem.NotReachable), choices), way) }
        fact("Laptop", "Offline")
        says("Offline · as of 7:05 AM")
        says("Reminders and laptop · as of 7:05 AM")
        fact("Bot", "running · as of 7:05 AM")
        fact("Place", "New Delhi")
        press("Dark")
        press("Show bill amounts")
        assertEquals(Appearance.Dark to false, choices.appearance.value to choices.showAmounts.value)
    }

    @Test
    fun `without a token only the phone and the way to connect are shown`() {
        show { SettingsScreen(data(FakeRepository(problem = Problem.NotConnected), connections = FakeConnections(hasToken = false)), way) }
        fact("Token", "missing")
        silent("Reminders and laptop", "Saved in Dincharya")
        press("Connect")
        assertEquals(listOf(Routes.CONNECTION), way.opened)
        says("Appearance")
    }

    @Test
    fun `deleting the saved data asks first`() {
        val connections = FakeConnections()
        show { SettingsScreen(data(connections = connections), way) }
        says("Saved today, 7:05 AM. The laptop keeps everything")
        press("Delete saved data")
        compose.onNode(hasText("Cancel")).performClickInDialog()
        compose.runOnIdle { assertNotNull(connections.lastSaved.value) }
        press("Delete saved data")
        compose.onNode(hasText("Delete")).performClickInDialog()
        compose.runOnIdle { assertNull(connections.lastSaved.value) }
        fact("Saved data", "none")
    }

    @Test
    fun `after the deletion the database of the phone is empty`() {
        val app = ApplicationProvider.getApplicationContext<Context>()
        val store = AnswerStore(app)
        for ((path, file) in mapOf("bills" to "bills", "agenda?from=2027-02-09&to=2027-02-16" to "agenda.week", "settings" to "settings", "health" to "health"))
            store.save(path, example(file), exampleClock.instant())
        val keys = ConnectionStore(app) { testKey() }.apply { save(USUAL_ADDRESS, "invented") }
        val away = object : Wire {
            override suspend fun get(path: String): String = throw IOException("away")
            override suspend fun ask(question: String): String = throw IOException("away")
            override suspend fun act(action: Action): String = throw IOException("away")
        }
        val scope = CoroutineScope(Dispatchers.Unconfined + SupervisorJob())
        val laptop = Laptop(store, keys, scope, exampleClock, Dispatchers.Unconfined, { true }) { away }
        show { SettingsScreen(AppData(laptop, laptop, FakePhoneChoices(), exampleClock), way) }
        fact("Place", "New Delhi")
        press("Delete saved data")
        compose.onNode(hasText("Delete")).performClickInDialog()
        fact("Saved data", "none")
        fact("Last read", "not yet")
        silent("New Delhi", "₹")
        assertEquals(emptyList<String>(), AnswerStore(app).paths(""))
        assertEquals("invented", keys.token())
        scope.cancel()
    }

    @Test
    fun `a Telegram that refuses the bot is said, and a good one is not`() {
        var look by mutableStateOf(TelegramLook(TelegramState.Ok, null, exampleClock.now()))
        val base = FakeRepository("health")
        val some = object : Repository by base {
            override fun health() = base.health().map { it.copy(data = it.data!!.copy(bot = Bot(true, true, look))) }
        }
        show { key(look) { StatusScreen(data(some), way) } }
        silent("Telegram")
        look = look.copy(state = TelegramState.Refused, code = 401); fact("Telegram", "refuses the bot. Check its token on the laptop")
        look = look.copy(code = 409); fact("Telegram", "another program reads the bot’s messages. Reminders still go out")
    }

    @Test
    fun `saved details never say now`() {
        show { StatusScreen(data(FakeRepository("health.trouble", saved = true, problem = Problem.NotReachable)), way) }
        fact("State", "stopped · as of 7:05 AM")
        says("Reminders · as of 7:05 AM", "Last 7 days · as of 7:05 AM")
        compose.onNode(hasText("Now")).assertDoesNotExist()
    }

    private fun androidx.compose.ui.test.SemanticsNodeInteraction.performClickInDialog() =
        performSemanticsAction(androidx.compose.ui.semantics.SemanticsActions.OnClick)

    /** What was sent to the connection; the rest is the fake. */
    private class Recorded(val fake: FakeConnections = FakeConnections()) : Connections by fake {
        val calls = mutableListOf<String>()
        override suspend fun test(address: String, token: String) = fake.test(address, token).also { calls += "test $address $token" }
        override suspend fun connect(address: String, token: String) = fake.connect(address, token).also { calls += "save $address $token" }
    }

    @Test
    fun `a token is tested and saved, and never shown again`() {
        val connections = Recorded(FakeConnections(hasToken = false))
        show { ConnectionScreen(data(connections = connections), way) }
        says("This phone is not connected to your laptop yet."); says("1. On the laptop, run the command “pair”. It shows a picture.")
        press("Type address and token instead")
        fact("Token", "missing")
        silent("Forget the token")
        val fields = compose.onAllNodes(hasSetTextAction())
        fields[0].performTextReplacement("http://127.0.0.1:9000")
        fields[1].performTextInput("secret-words")
        fun visible() = compose.onAllNodes(SemanticsMatcher("any") { true }, useUnmergedTree = true).fetchSemanticsNodes()
            .any { "secret" in "${it.config.getOrNull(SemanticsProperties.EditableText)} ${it.config.getOrNull(SemanticsProperties.Text)}" }
        assertFalse(visible())
        press("Test")
        says("The laptop answers, and the token is right.")
        press("Save")
        says("Saved. The laptop answers, and the token is right.")
        fact("Token", "saved on this phone")
        assertEquals("", fields[1].fetchSemanticsNode().config[SemanticsProperties.EditableText].text)
        // after saving, the saved token is tested: the field is empty
        assertEquals(listOf("test http://127.0.0.1:9000 secret-words", "save http://127.0.0.1:9000 secret-words", "test http://127.0.0.1:9000 "), connections.calls)
    }

    @Test
    fun `forgetting the token asks first`() {
        val connections = FakeConnections()
        show { ConnectionScreen(data(connections = connections), way) }
        press("Forget the token")
        assertTrue(connections.state.value!!.hasToken)
        compose.onNode(hasText("Forget")).performClickInDialog()
        says("This phone is not connected to your laptop yet.")
        assertFalse(connections.state.value!!.hasToken)
    }

    @Test
    fun `a laptop that is away says why, and that the phone tries by itself`() {
        val connections = FakeConnections()
        connections.link.value = Link(LinkState.LaptopAway, lastGood = exampleClock.now())
        show { ConnectionScreen(data(connections = connections), way) }
        says("The laptop does not answer. Is it on, and is Tailscale on at both ends?"); says("The phone tries again by itself."); fact("Last read", "7:05 AM")
    }

    @Test
    fun `each failure of the test says what to do`() {
        for ((problem, text) in mapOf(
            Problem.NotConnected to "Enter the token first.",
            Problem.NotReachable to "No answer from the laptop. Is it on, and is the phone connected to it?",
            Problem.TokenRefused to "The laptop does not accept this token. Make a new one on the laptop.",
            Problem.BadAddress to "This address cannot be used. It must begin with https.",
            Problem.Unexpected to "The laptop answered, but this could not be read.",
        )) {
            show { ConnectionScreen(data(connections = FakeConnections(problem = problem)), way) }
            press("Type address and token instead"); press("Test")
            says(text)
        }
    }

    @Test
    fun `all details name every trouble`() {
        show { StatusScreen(data("health.trouble"), way) }
        fact("State", "stopped")
        fact("Database", "running")
        fact("Dates on hold", "1")
        fact("Missed while off", "1")
        fact("Replies not confirmed", "2")
        fact("Yoga", "Wed, 3 Feb, 7:30 AM · may not have arrived")
        fact("Yoga", "Sat, 6 Feb, 7:30 AM · missed while off")
        fact("Weekly restore check", "failed, Sun, 7 Feb, 3:40 AM. Last good: Sun, 31 Jan, 3:40 AM")
        fact("Copy of the backup", "not set up")
        show { StatusScreen(data("health.no-database"), way) }
        fact("State", "not available now")
        fact("Database", "does not run")
        fact("Last backup", "nothing recorded")
    }
}
