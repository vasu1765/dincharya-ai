package app.dincharya.ui.assistant

import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.test.assertTextContains
import androidx.compose.ui.test.hasSetTextAction
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.test.performTextInput
import androidx.lifecycle.HasDefaultViewModelProviderFactory
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleRegistry
import androidx.lifecycle.SAVED_STATE_REGISTRY_OWNER_KEY
import androidx.lifecycle.SavedStateViewModelFactory
import androidx.lifecycle.VIEW_MODEL_STORE_OWNER_KEY
import androidx.lifecycle.ViewModelProvider
import androidx.lifecycle.ViewModelStore
import androidx.lifecycle.ViewModelStoreOwner
import androidx.lifecycle.enableSavedStateHandles
import androidx.lifecycle.viewmodel.CreationExtras
import androidx.lifecycle.viewmodel.MutableCreationExtras
import androidx.lifecycle.viewmodel.compose.LocalViewModelStoreOwner
import androidx.savedstate.SavedStateRegistryController
import androidx.savedstate.SavedStateRegistryOwner
import androidx.test.core.app.ApplicationProvider
import app.dincharya.change.Changes
import app.dincharya.change.LocalChanges
import app.dincharya.change.Unfinished
import app.dincharya.core.now
import app.dincharya.data.AppData
import app.dincharya.data.Exchange
import app.dincharya.data.FakeCalls
import app.dincharya.data.FakeConnections
import app.dincharya.data.FakePhoneChoices
import app.dincharya.data.FakeRepository
import app.dincharya.data.Loaded
import app.dincharya.data.Problem
import app.dincharya.data.Reply
import app.dincharya.data.ReplyKind
import app.dincharya.data.Repository
import app.dincharya.data.exampleClock
import app.dincharya.ui.Language
import app.dincharya.ui.March
import app.dincharya.ui.Recorder
import app.dincharya.ui.assertReadable
import app.dincharya.ui.dataOf
import app.dincharya.ui.show
import app.dincharya.ui.theme.DincharyaTheme
import kotlinx.coroutines.awaitCancellation
import kotlinx.coroutines.flow.MutableStateFlow
import org.junit.Assert.assertEquals
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

@RunWith(RobolectricTestRunner::class)
class AssistantScreenTest {
    @get:Rule
    val compose = createComposeRule()
    private val nav = Recorder()

    private fun start(repository: Repository = FakeRepository(), text: String? = null) = compose.show { AssistantScreen(dataOf(repository), nav, text) }
    private val field get() = compose.onNode(hasSetTextAction())
    private fun says(text: String) = compose.onNodeWithText(text, substring = true).assertExists()
    private fun silent(text: String) = compose.onNodeWithText(text, substring = true).assertDoesNotExist()
    private fun ask(text: String) { field.performTextInput(text); compose.onNodeWithContentDescription("Send").performClick() }

    @Test
    fun `at first there are examples, and a tap sends one`() {
        val repository = FakeRepository()
        start(repository)
        says("you see it before anything is saved."); says("How often did I do Yoga this week?")
        compose.onNodeWithText("Which bills are open?").performClick()
        assertEquals(listOf("Which bills are open?"), repository.asked)
        silent("What is the Tithi today?")
        compose.onNodeWithText("Examples").performClick()
        says("What is the Tithi today?")
        compose.onNodeWithText("Examples").performClick()
        says("but bills are off")
    }

    @Test
    fun `examples name only parts that are on`() {
        start(FakeRepository("settings.defaults"))
        says("What is the Tithi today?"); silent("bills are open?"); silent("How often")
    }

    @Test
    fun `an answer has a link that opens the screen`() {
        start()
        ask("What is on today?")
        says("4:00 PM to 4:45 PM · Dentist"); field.assertTextContains("")
        compose.onNodeWithText("Open 9 February").performClick()
        assertEquals(listOf("calendar/day/2027-02-09"), nav.opened)
    }

    @Test
    fun `hidden amounts are hidden in answers too, for eyes and for TalkBack, until a tap`() {
        val base = FakeRepository()
        val reply = Reply(ReplyKind.Answer, "Electricity ₹1,240.50, Rent ₹36,000", null, app.dincharya.data.Language.En, emptyList(), null)
        val talk = MutableStateFlow(listOf(Exchange(1, exampleClock.now(), "How much did I pay?", reply)))
        val data = dataOf(object : Repository by base { override val conversation = talk }, showAmounts = false)
        compose.show { AssistantScreen(data, nav, null) }
        says("Electricity ₹ ••••, Rent ₹ ••••"); silent("1,240"); silent("36,000")
        compose.onNodeWithText("Electricity", substring = true).performClick()
        says("Electricity ₹1,240.50, Rent ₹36,000")
    }

    @Test
    fun `a wish to change something shows the check, and Confirm saves it once`() {
        val laptop = FakeCalls()
        compose.show { AssistantScreen(AppData(FakeRepository(), FakeConnections(), FakePhoneChoices(), exampleClock, laptop), nav, null) }
        ask("Move yoga to 8 AM tomorrow")
        says("No changes made yet"); assertEquals(0, laptop.saved.size)
        compose.onNodeWithText("Confirm").performScrollTo().performClick()
        says("It is saved."); silent("Don’t save"); assertEquals(1, laptop.saved.size)
        assertEquals(listOf("text.send", "preview.confirm"), laptop.sent.map { it.kind })
        ask("Move yoga to 8 AM tomorrow")                                // only the newest has buttons
        says("Yoga is moved."); compose.onNodeWithText("Don’t save").performScrollTo().performClick()
        says("Not saved. “Don’t save” was pressed."); compose.onNodeWithText("Check it again").performScrollTo().performClick(); says("No changes made yet")
    }

    @Test
    fun `an earlier check says how it ended, also when that happened in Telegram`() {
        val laptop = FakeCalls()
        val data = AppData(FakeRepository(), FakeConnections(), FakePhoneChoices(), exampleClock, laptop)
        val changes = Changes(laptop, Unfinished(ApplicationProvider.getApplicationContext<android.content.Context>().getSharedPreferences("changes", 0)))
        var visit by mutableStateOf(0)                                   // another visit has another model, as after leaving the Assistant
        compose.show { CompositionLocalProvider(LocalChanges provides changes) { key(visit) { CompositionLocalProvider(LocalViewModelStoreOwner provides remember { Owner() }) { AssistantScreen(data, nav, null) } } } }
        ask("Move yoga to 8 AM tomorrow")
        says("No changes made yet")
        for ((code, words) in listOf(
            "saved" to "“Move yoga to 8 AM tomorrow” was saved.", "declined" to "Not saved. “Don’t save” was pressed.", "expired" to "Not saved. Nobody confirmed it within 15 minutes.",
            "changed" to "Not saved. It was changed in the meantime.", "superseded" to "Not saved. A newer one took its place.",
        )) { laptop.closed[laptop.sent.first().id] = code; visit++; compose.waitForIdle(); says(words) }
        laptop.closed.clear(); visit++; compose.waitForIdle(); says("Not saved yet.")
        laptop.next += FakeCalls.unknown; visit++; compose.waitForIdle(); says("Without the laptop I can’t see how this ended.")
        assertEquals(1, laptop.sent.size)
    }

    private class Owner : ViewModelStoreOwner, HasDefaultViewModelProviderFactory, SavedStateRegistryOwner {
        private val lifecycleOwner = LifecycleRegistry(this)
        private val saved = SavedStateRegistryController.create(this)
        override val viewModelStore = ViewModelStore()
        override val lifecycle: Lifecycle get() = lifecycleOwner
        override val savedStateRegistry get() = saved.savedStateRegistry
        override val defaultViewModelProviderFactory: ViewModelProvider.Factory = SavedStateViewModelFactory()
        override val defaultViewModelCreationExtras: CreationExtras get() = MutableCreationExtras().also {
            it[SAVED_STATE_REGISTRY_OWNER_KEY] = this; it[VIEW_MODEL_STORE_OWNER_KEY] = this
        }
        init { enableSavedStateHandles(); saved.performRestore(null) }
    }

    @Test
    fun `with the bot off a wish says so in each language, and can be tried again`() {
        val laptop = FakeCalls()
        laptop.next += List(4) { FakeCalls.botOff }
        var language by mutableStateOf(Language.Hindi)
        val data = AppData(FakeRepository(), FakeConnections(), FakePhoneChoices(), exampleClock, laptop)
        compose.setContent { DincharyaTheme(false, language) { AssistantScreen(data, nav, "Move yoga to 8 AM tomorrow") } }
        compose.onNodeWithContentDescription("भेजें").performClick(); says("बदलाव के लिए बॉट चाहिए")
        language = Language.Hinglish; compose.waitForIdle(); says("badlav ke liye bot chahiye")
        language = Language.English; compose.waitForIdle(); says("changes need the bot")
        laptop.next.clear()
        compose.onNodeWithText("Try again").performScrollTo().performClick()
        says("No changes made yet"); assertEquals(1, laptop.sent.map { it.id }.toSet().size)
    }

    @Test
    fun `a question of the laptop can be pressed or typed`() {
        val laptop = FakeCalls()
        laptop.next += FakeCalls.done("""{"type":"question","text":"Is that 4 AM or 4 PM?","options":[{"label":"4 AM","choice":"c1"},{"label":"4 PM","choice":"c2"}]}""")
        compose.show { AssistantScreen(AppData(FakeRepository(), FakeConnections(), FakePhoneChoices(), exampleClock, laptop), nav, null) }
        ask("Move yoga to 8 AM tomorrow")
        says("Is that 4 AM or 4 PM?")
        ask("4 pm")
        assertEquals(listOf("text.send", "text.send"), laptop.sent.map { it.kind }); says("No changes made yet")
    }

    @Test
    fun `an unclear question has choices, and each sends its full question`() {
        val repository = FakeRepository()
        start(repository)
        ask("Parso ka panchang")
        says("Which day do you mean?")
        compose.onNodeWithText("Two days ago, 7 Feb").performClick()
        assertEquals(listOf("Parso ka panchang", "/panchang 2027-02-07"), repository.asked)
        says("I can’t help with that."); says("What do I have today?")
    }

    @Test
    fun `offline the question stays in the field and is not sent later`() {
        val repository = FakeRepository(saved = true, problem = Problem.NotReachable)
        start(repository)
        says("Offline · as of 7:05 AM")
        ask("Which bills?")
        says("No connection to the laptop. Your question is still here."); field.assertTextContains("Which bills?")
        assertEquals(1, repository.asked.size)
        compose.onNodeWithText("Try again").performClick()
        assertEquals(listOf("Which bills?", "Which bills?"), repository.asked)
    }

    @Test
    fun `another trouble is not called a missing connection`() {
        val base = FakeRepository()
        start(object : Repository by base { override suspend fun ask(question: String) = Loaded<Reply>(problem = Problem.CalendarAway) })
        ask("Tithi?")
        says("The Panchang is not available now."); silent("No connection"); field.assertTextContains("Tithi?")
    }

    @Test
    fun `without an answer after 10 s it can be asked again`() {
        var asked = 0
        val base = FakeRepository()
        start(object : Repository by base { override suspend fun ask(question: String): Loaded<Reply> { asked++; awaitCancellation() } })
        ask("Tithi?")
        says("Tithi?")
        compose.mainClock.advanceTimeBy(10_500)
        says("No answer yet.")
        compose.onNodeWithText("Try again").performClick()
        compose.mainClock.advanceTimeBy(100)
        assertEquals(2, asked)
    }

    @Test
    fun `a text from elsewhere fills the field and is not sent`() {
        val repository = FakeRepository()
        start(repository, "Kal 5 baje?")
        field.assertTextContains("Kal 5 baje?")
        assertEquals(emptyList<String>(), repository.asked)
    }

    @Test
    fun `without a token it leads to the connection`() {
        compose.show { AssistantScreen(dataOf(FakeRepository(problem = Problem.NotConnected), connections = FakeConnections(hasToken = false)), nav, null) }
        compose.onNodeWithText("Connect").performClick()
        assertEquals(listOf("settings/connection"), nav.opened)
    }

    @Test
    @Config(qualifiers = "+w320dp")
    fun `nothing is cut at 320 dp and 200 percent`() {
        val march = March()
        compose.show(Language.Hindi, 2f) { AssistantScreen(dataOf(march, march.clock), nav, null) }
        compose.assertReadable()
        compose.onNodeWithText("उदाहरण").performClick()
        compose.assertReadable()
    }
}
