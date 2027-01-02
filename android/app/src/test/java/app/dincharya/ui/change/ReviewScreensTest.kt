package app.dincharya.ui.change

import android.content.Context
import android.content.Intent
import android.net.Uri
import android.os.Looper
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.lifecycle.SavedStateHandle
import androidx.test.core.app.ApplicationProvider
import app.dincharya.change.Changes
import app.dincharya.change.Ended
import app.dincharya.change.LocalChanges
import app.dincharya.change.Unfinished
import app.dincharya.change.Work
import app.dincharya.data.Action
import app.dincharya.data.AppData
import app.dincharya.data.FakeCalls
import app.dincharya.data.FakeCalls.Companion.done
import app.dincharya.data.FakeConnections
import app.dincharya.data.FakePhoneChoices
import app.dincharya.data.FakeRepository
import app.dincharya.data.exampleClock
import app.dincharya.ui.March
import app.dincharya.ui.Recorder
import app.dincharya.ui.assistant.AssistantModel
import app.dincharya.ui.dashboard.TodayScreen
import app.dincharya.ui.show
import java.time.LocalDate
import java.time.LocalTime
import kotlinx.coroutines.runBlocking
import kotlinx.serialization.json.JsonObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config

/** Independent review of M12: each test states what the owner may expect. */
@RunWith(RobolectricTestRunner::class)
@Config(qualifiers = "+w360dp-h800dp")
class ReviewScreensTest {
    @get:Rule
    val compose = createComposeRule()
    private val laptop = FakeCalls()
    private val unfinished = Unfinished(ApplicationProvider.getApplicationContext<Context>().getSharedPreferences("changes", 0))
    private val changes = Changes(laptop, unfinished)
    private val repository = FakeRepository()
    private val data = AppData(repository, FakeConnections(), FakePhoneChoices(), exampleClock, laptop)
    private val wish = "Move yoga to 8 AM tomorrow"

    private fun idle() = shadowOf(Looper.getMainLooper()).idle()
    private fun assistant() = AssistantModel(data, changes, SavedStateHandle(), null)
    private fun AssistantModel.type(text: String) { field = text; sendField(); idle() }

    @Test
    fun `the start date of a schedule from last year can be opened`() {
        compose.show { DateDialog(LocalDate.of(2026, 12, 28), LocalDate.of(2027, 1, 2), {}) {} }
        compose.waitForIdle()
    }

    @Test
    fun `a saved form does not come back as an unsaved one after the end of the app`() {
        val handle = SavedStateHandle()
        fun model() = FormModel(handle, changes, data, null)
        val first = model()
        first.set(Draft("Dentist", LocalDate.of(2027, 3, 5), LocalTime.of(16, 0)))
        first.preview(); idle()
        first.change.confirm(); idle()
        assertEquals("created", first.change.state.saved!!.outcome)
        val again = model(); idle()
        assertTrue("the filled form is back and nothing says that it was saved", again.change.state.saved != null || again.draft.text.isEmpty())
    }

    @Test
    fun `what is typed in the Assistant while a result is awaited is not lost`() {
        val model = assistant()
        model.type(wish)
        laptop.next += List(50) { FakeCalls.unknown }
        model.change.confirm(); idle()
        assertEquals(Work.Unsure, model.change.state.work)
        model.type("Which bills are open?")
        assertTrue("neither in the field nor sent", "bills" in model.field || model.waiting.isNotEmpty() || "Which bills are open?" in repository.asked)
    }

    @Test
    fun `an answer typed to a question of the bot is not lost offline`() {
        val model = assistant()
        laptop.next += done("""{"type":"question","text":"Is that 4 AM or 4 PM?","options":[]}""")
        model.type(wish)
        assertTrue(model.change.state.said!!.asks)
        laptop.next += FakeCalls.offline
        model.type("4 pm, and call it Dentist")
        assertEquals("4 pm, and call it Dentist", model.field)
    }

    @Test
    fun `Check it again on an older one does not call a saved change not saved`() {
        val model = assistant()
        model.type(wish)
        model.change.decline(); model.declined(); idle()                 // the first: "Don't save", so it offers "Check it again"
        model.type(wish)
        val (first, second) = repository.conversation.value.map { it.id }
        laptop.next += List(2) { FakeCalls.unknown }
        model.change.confirm(); idle()
        assertEquals(Work.Unsure, model.change.state.work)
        model.begin(model.exchange(first)!!); idle()
        laptop.next.clear(); laptop.next += done(FakeCalls.SAVED)
        model.change.askNow(); idle()
        assertEquals("created", model.change.state.saved!!.outcome)
        assertNotEquals("the second was saved", Ended.Superseded, runBlocking { model.ended(second) })
        assertEquals("the saved one belongs to the second", second, model.changing)
    }

    @Test
    fun `an error of the laptop is not called not saved on Today`() {
        val march = March()
        unfinished.add(Action("id-1", "preview.confirm", JsonObject(emptyMap())), "Dentist")
        laptop.next += FakeCalls.refused("internal", "An error on the laptop. Look at the schedule again.")
        compose.show { CompositionLocalProvider(LocalChanges provides changes) { TodayScreen(AppData(march, FakeConnections(), FakePhoneChoices(), march.clock, laptop), Recorder()) } }
        compose.onNodeWithText("was not saved", substring = true).assertDoesNotExist()
    }

    @Test
    fun `Android's own log line for a pairing link has no token`() {
        val text = Intent(Intent.ACTION_VIEW, Uri.parse("dincharya://connect?address=https%3A%2F%2Flaptop.example&token=invented-token-0123456789")).toString()
        assertFalse(text, "invented-token" in text)
    }
}
