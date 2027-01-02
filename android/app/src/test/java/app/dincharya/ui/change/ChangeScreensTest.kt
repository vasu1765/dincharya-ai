package app.dincharya.ui.change

import android.content.Context
import android.content.Intent
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.test.assertIsNotEnabled
import androidx.compose.ui.test.assertIsSelected
import androidx.compose.ui.test.assertTextContains
import androidx.compose.ui.test.hasScrollAction
import androidx.compose.ui.test.hasSetTextAction
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.isToggleable
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.test.performScrollToNode
import androidx.compose.ui.test.performTextInput
import androidx.compose.ui.unit.Density
import androidx.lifecycle.SavedStateHandle
import androidx.test.core.app.ApplicationProvider
import app.dincharya.change.Changes
import app.dincharya.change.Channel
import app.dincharya.change.LocalChanges
import app.dincharya.change.Missing
import app.dincharya.change.PhoneReminders
import app.dincharya.change.RemindersState
import app.dincharya.change.Unfinished
import app.dincharya.change.Unsent
import app.dincharya.core.now
import app.dincharya.data.Action
import app.dincharya.data.AppData
import app.dincharya.data.ChangedDate
import app.dincharya.data.ChangedKind
import app.dincharya.data.Connections
import app.dincharya.data.Exchange
import app.dincharya.data.FakeCalls
import app.dincharya.data.FakeCalls.Companion.done
import app.dincharya.data.FakeCalls.Companion.preview
import app.dincharya.data.FakeConnections
import app.dincharya.data.FakePhoneChoices
import app.dincharya.data.Loaded
import app.dincharya.data.Problem
import app.dincharya.data.Reply
import app.dincharya.data.ReplyKind
import app.dincharya.data.Repository
import app.dincharya.data.ScheduleKind
import app.dincharya.data.Sent
import app.dincharya.data.apiJson
import app.dincharya.ui.Language
import app.dincharya.ui.March
import app.dincharya.ui.Recorder
import app.dincharya.ui.assertReadable
import app.dincharya.ui.calendar.ScheduleScreen
import app.dincharya.ui.dashboard.TodayScreen
import app.dincharya.ui.settings.ConnectionScreen
import app.dincharya.ui.show
import app.dincharya.ui.theme.DincharyaTheme
import java.time.LocalDate
import java.time.LocalTime
import java.time.OffsetDateTime
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.map
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.jsonObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

/** March, with the fields that M12 adds to schedules and settings. */
internal fun changeable(base: March = March()): Repository = object : Repository by base {
    override fun schedules() = base.schedules().map { all ->
        all.copy(data = all.data!!.copy(schedules = all.data!!.schedules.map { one ->
            one.copy(repeat = apiJson.parseToJsonElement(
                if (one.kind == ScheduleKind.Lunar) """{"kind":"lunar_monthly","tithi":11,"paksha":"shukla"}""" else """{"kind":"weekly","weekdays":[1,3,4,6],"from":"2027-03-01"}""",
            ).jsonObject)
        }))
    }
    private val talk = MutableStateFlow(emptyList<Exchange>())
    override val conversation = talk
    override suspend fun ask(question: String): Loaded<Reply> {
        val reply = Reply(ReplyKind.Change, question, null, app.dincharya.data.Language.En, emptyList(), null)
        talk.value += Exchange(talk.value.size + 1L, base.clock.now(), question, reply)
        return Loaded(reply, base.clock.now())
    }
    override fun settings() = base.settings().map { it.copy(data = it.data!!.copy(revision = 4, twoDays = "first")) }
}

internal class FakeReminders(state: RemindersState = RemindersState()) : PhoneReminders {
    override val state = MutableStateFlow(state)
    var refreshed = 0
    override suspend fun choose(channel: Channel): Boolean { state.value = state.value.copy(channel = channel); return true }
    override fun refresh(always: Boolean) { refreshed++ }
    override fun settingsFor(missing: Missing) = if (missing == Missing.NotConfirmed) null else Intent("test")
}

@RunWith(RobolectricTestRunner::class)
@Config(qualifiers = "+w360dp-h800dp")
class ChangeScreensTest {
    @get:Rule
    val compose = createComposeRule()
    private val nav = Recorder()
    private val laptop = FakeCalls()
    private val march = March()
    private val reminders = FakeReminders()
    private val unfinished = Unfinished(ApplicationProvider.getApplicationContext<Context>().getSharedPreferences("changes", 0))
    private val data = AppData(changeable(march), FakeConnections(), FakePhoneChoices(), march.clock, laptop)

    private fun show(language: Language = Language.English, text: Float = 1f, content: @Composable () -> Unit) =
        compose.show(language, text) { CompositionLocalProvider(LocalChanges provides Changes(laptop, unfinished, reminders)) { content() } }
    private fun form(date: LocalDate? = null) = show { FormScreen(data, nav, null, date) }
    private fun says(text: String) = compose.onNodeWithText(text, substring = true).assertExists()
    private fun silent(text: String) = compose.onNodeWithText(text, substring = true).assertDoesNotExist()
    private fun press(text: String) = compose.onNodeWithText(text).performClick()
    private fun far(text: String) = compose.onNodeWithText(text, substring = true).performScrollTo()
    private fun list(text: String) = compose.onNode(hasScrollAction()).performScrollToNode(hasText(text, substring = true))
    private val field get() = compose.onNode(hasSetTextAction())
    private fun Action.same(text: String) = assertEquals(FakeCalls.json(text), fields)

    @Test
    fun `a sentence, Preview, Confirm`() {
        form()
        field.performTextInput("Dentist\ntomorrow 4 pm"); press("Preview")     // pasted: the laptop takes one line
        laptop.sent.single().let { assertEquals("text.send", it.kind); it.same("""{"text":"Dentist tomorrow 4 pm"}""") }
        says("No changes made yet"); says("4:00 PM to 4:30 PM"); says("5 March 2027"); says("You can answer until 12:25 PM")
        compose.onNodeWithText("Confirm").performScrollTo().performClick()
        says("It is saved."); says("Confirmed at 12:10 PM"); silent("No changes made yet"); silent("Don’t save"); assertEquals(1, reminders.refreshed)
        press("Open the schedule"); assertEquals(listOf("schedule/Dentist"), nav.replaced)
    }

    @Test
    fun `a question under the line has its answers as buttons`() {
        form()
        laptop.next += done("""{"type":"question","text":"Is that 4 AM or 4 PM?","options":[{"label":"4 AM","choice":"c1"},{"label":"4 PM","choice":"c2"}]}""")
        field.performTextInput("Dentist tomorrow at 4"); press("Preview")
        says("Is that 4 AM or 4 PM?"); field.assertTextContains("Dentist tomorrow at 4")
        press("4 PM"); laptop.sent.last().same("""{"choice":"c2"}"""); says("No changes made yet")
    }

    @Test
    fun `what is missing is said at its line, and nothing is sent`() {
        form(LocalDate.of(2027, 3, 9))
        says("Tue, 9 Mar"); press("Preview")
        says("Write what it is."); says("Choose a time."); assertTrue(laptop.sent.isEmpty())
        says("Only the title goes here. Check the date and time below.")
    }

    @Test
    fun `without a connection the form stays`() {
        form()
        laptop.next += FakeCalls.offline
        field.performTextInput("Dentist tomorrow 4 pm"); press("Preview")
        says("No connection to the laptop. Your entries stay here."); field.assertTextContains("Dentist tomorrow 4 pm")
        press("Preview"); says("No changes made yet"); assertEquals(1, laptop.sent.map { it.id }.toSet().size)
    }

    @Test
    fun `with the bot off the form and the check say what is needed and stay`() {
        form()
        laptop.next += FakeCalls.botOff
        field.performTextInput("Dentist tomorrow 4 pm"); press("Preview")
        says("You can read everything, but changes need the bot"); says("Nothing was saved. Your entries stay here."); field.assertTextContains("Dentist tomorrow 4 pm")
        press("Preview"); laptop.next += FakeCalls.botOff; far("Confirm").performClick()
        says("it is not running on the laptop"); far("Confirm").performClick(); says("It is saved."); assertEquals(1, laptop.saved.size)
    }

    @Test
    fun `while it is not known whether it was saved there is no Confirm`() {
        form()
        field.performTextInput("Dentist tomorrow 4 pm"); press("Preview"); compose.waitForIdle()
        compose.mainClock.autoAdvance = false                            // it would ask until it knows
        laptop.next += listOf(FakeCalls.unknown, FakeCalls.unknown)
        compose.onNodeWithText("Confirm").performClick(); compose.mainClock.advanceTimeBy(300)
        says("I don’t know yet whether this was saved."); silent("Confirm"); silent("Don’t save"); silent("No changes made yet"); silent("You can answer")
        laptop.next.clear(); laptop.next += done(FakeCalls.SAVED)
        press("Check save status"); compose.mainClock.advanceTimeBy(300)
        says("It is saved."); assertEquals(2, laptop.sent.size)
    }

    @Test
    fun `turning the phone and the end of the app keep the form and the check`() {
        val handle = SavedStateHandle()
        fun model() = FormModel(handle, Changes(laptop, unfinished, reminders), data, null)
        val filled = Draft("Walk", LocalDate.of(2027, 3, 9), LocalTime.of(17, 30), RepeatDraft(RepeatKind.Weekly, weekdays = setOf(2)), reminders = listOf(15))
        val first = model()
        first.set(filled); assertEquals(filled, model().draft)
        first.preview(); compose.waitForIdle()
        val again = model()
        assertEquals("preview-1", again.change.state.preview!!.previewId); assertEquals(filled, again.draft); assertEquals(1, laptop.sent.size)
    }

    @Test
    fun `a typed form is not left without a question`() {
        form()
        field.performTextInput("Dentist"); compose.onNodeWithContentDescription("Back").performClick()
        says("Discard this?"); assertEquals(0, nav.backs)
        press("Discard"); assertEquals(1, nav.backs)
    }

    @Test
    fun `repeats by weekday, by month and lunar`() {
        form()
        field.performTextInput("Walk")
        compose.onNodeWithText("Repeats").performClick(); press("Every week")
        compose.onNodeWithContentDescription("Monday").performClick(); compose.onNodeWithContentDescription("Thursday").performClick()
        compose.onNodeWithContentDescription("More: Every week").performScrollTo().performClick(); says("Every 2 weeks")
        val days = listOf("Monday", "Sunday").map { compose.onNodeWithContentDescription(it).fetchSemanticsNode().boundsInRoot.center.y }
        assertEquals(days[0], days[1], 1f)                               // all seven in one row
        press("Done"); says("Every 2 weeks, Mon, Thu"); says("next possible date")
        compose.onNodeWithText("Repeats").performClick(); press("On a lunar day"); press("Shukla"); far("11 · Shukla Ekadashi").performClick()
        compose.onNodeWithText("11 · Shukla Ekadashi").assertIsSelected()
        press("Done"); says("Every Shukla Ekadashi"); silent("Starts on")
        press("Preview"); says("Choose a time.")
    }

    @Test
    fun `overlaps are all listed before Save anyway`() {
        form()
        val two = (1..2).joinToString(",", "[", "]") { """{"title":"Call $it","starts":"2027-03-05T16:1$it:00+05:30","ends":"2027-03-05T16:40:00+05:30","new_starts":"2027-03-05T16:00:00+05:30"}""" }
        laptop.next += done(preview("create", "Dentist", FakeCalls.DENTIST, overlaps = two))
        field.performTextInput("Dentist"); press("Preview")
        says("At the same time (2)"); says("5 March 2027, 4:11 PM to 4:40 PM, Call 1"); says("Call 2"); silent("Confirm")
        far("Change the time").performClick(); field.assertTextContains("Dentist")
        laptop.next += done(preview("create", "Dentist", FakeCalls.DENTIST, overlaps = two)); press("Preview")
        far("Save anyway").performClick(); says("It is saved.")
    }

    @Test
    fun `only what differs is sent, and the check says what it was`() {
        show { FormScreen(data, nav, "Walk", null) }
        says("Every week, Mon, Wed, Thu, Sat"); press("Preview"); says("Nothing is different yet."); assertTrue(laptop.sent.isEmpty())
        press("Length"); press("30 min"); press("Done")
        laptop.next += done(preview(
            "change", "Walk", """{"title":"Walk","repeat_text":"Every Mon","time":"17:30","duration_minutes":30,"reminders_before":[0]}""",
            """{"title":"Walk","repeat_text":"Every Mon","time":"17:30","duration_minutes":40,"reminders_before":[0]}""",
        ))
        press("Preview")
        laptop.sent.single().same("""{"schedule_id":"Walk","revision":1,"duration_minutes":30}""")
        says("5:30 PM to 6:00 PM, was 5:30 PM to 6:10 PM"); silent("Every Mon")
    }

    private val start = OffsetDateTime.parse("2027-03-04T17:30:00+05:30")
    private fun schedule(id: String = "Walk", starts: OffsetDateTime? = start) = show { ScheduleScreen(data, nav, id, starts) }

    @Test
    fun `one date and all dates are two groups`() {
        schedule()
        list("This date: Thu, 4 Mar"); list("Skip it"); compose.onNodeWithText("Skip it", substring = true).performClick()
        laptop.sent.single().let { assertEquals("date.skip", it.kind); it.same("""{"schedule_id":"Walk","starts":"2027-03-04T17:30:00+05:30"}""") }
        says("Skip Walk once"); says("4 March 2027, 5:30 PM"); says("All other dates stay."); press("Don’t save"); list("All dates"); list("Pause")
        compose.onNodeWithText("Pause", substring = true).performClick(); laptop.sent.last().same("""{"schedule_id":"Walk","revision":1}""")
        says("Pause Walk"); says("until you start it again"); says("Every Mon, Wed, Thu and Sat at 5:30 PM"); silent("The text of the bot")
    }

    @Test
    fun `cancelling is asked, and then the schedule is left`() {
        schedule()
        list("Cancel the schedule"); compose.onNodeWithText("Cancel the schedule", substring = true).performClick()
        says("Cancel Walk?"); says("Keep it"); says("Every Mon, Wed, Thu and Sat at 5:30 PM"); says("All dates from now on end, and no more reminders come. What was before stays in the history.")
        laptop.next += done("""{"type":"saved","outcome":"cancelled","schedule_id":"Walk","text":"Walk is cancelled."}""")
        press("Cancel the schedule"); says("Walk is cancelled."); silent("Open the schedule"); press("Close"); assertEquals(1, nav.backs)
    }

    @Test
    fun `moving a date keeps the new time until it is saved`() {
        schedule()
        list("Move it"); compose.onNodeWithText("Move it", substring = true).performClick()
        says("Now Thu, 4 Mar, 5:30 PM")
        laptop.next += FakeCalls.refused("past", "That time is over.")
        press("Preview"); says("That time is over."); says("Now Thu, 4 Mar, 5:30 PM")
        laptop.sent.single().same("""{"schedule_id":"Walk","starts":"2027-03-04T17:30:00+05:30","to":"2027-03-04T17:30:00+05:30"}""")
        press("Preview"); says("Move Walk once"); press("Back to the form"); says("Now Thu, 4 Mar, 5:30 PM")
    }

    @Test
    fun `a paused one can start again, a lunar one says how to change it`() {
        var id by mutableStateOf("Piano")
        show { key(id) { ScheduleScreen(data, nav, id) } }
        list("Start again"); silent("This date"); silent("Name, time, repeat")
        id = "Puja"
        list("cancel it and add it again"); assertTrue(nav.opened.isEmpty())
    }

    @Test
    fun `a saved change reaches the other id of the schedule`() {
        schedule()
        list("Pause"); compose.onNodeWithText("Pause", substring = true).performClick(); laptop.next += done(FakeCalls.SAVED); press("Confirm")
        press("Open the schedule"); assertEquals(listOf("schedule/Dentist"), nav.replaced)
    }

    @Test
    fun `a shared setting is checked before it is saved`() {
        show { SettingScreen(data, nav, "language") }
        compose.onNodeWithText("Preview").assertIsNotEnabled()
        press("हिन्दी"); press("Preview")
        laptop.sent.single().let { assertEquals("settings.change", it.kind); it.same("""{"revision":4,"values":{"language":"hi"}}""") }
        says("No changes made yet"); press("Confirm"); says("It is saved."); press("Close"); assertEquals(1, nav.backs)
    }

    @Test
    fun `parts and the morning message`() {
        var name by mutableStateOf("parts")
        show { key(name) { if (name.isNotEmpty()) SettingScreen(data, nav, name) } }
        press("Bills"); press("Preview"); laptop.sent.last().same("""{"revision":4,"values":{"parts":{"bills":false}}}""")
    }

    @Test
    fun `no morning message is null`() {
        show { SettingScreen(data, nav, "morning") }
        compose.onNode(isToggleable()).performClick(); press("Preview")
        laptop.sent.last().same("""{"revision":4,"values":{"morning_message":null}}""")
    }

    @Test
    fun `where reminders come, what is missing and what is not sent`() {
        reminders.state.value = RemindersState(
            Channel.PhoneFirst, "Call the plumber", OffsetDateTime.parse("2027-03-04T13:00:00+05:30"), 41, OffsetDateTime.parse("2027-03-04T12:10:00+05:30"),
            listOf(Unsent(true, "Team call", OffsetDateTime.parse("2027-03-04T09:31:00+05:30"))), setOf(Missing.BatteryLimited, Missing.NotConfirmed),
        )
        show { RemindersScreen(data, nav) }
        says("Android limits this app to save battery"); says("1:00 PM · Call the plumber"); says("41"); says("Done for Team call, 9:31 AM")
        says("The morning message and the reflection question stay in Telegram"); says("The alarm sign")
        compose.onNodeWithText("This phone first", substring = true).assertIsSelected()
        compose.onNodeWithText("Telegram only", substring = true).performClick(); assertEquals(Channel.Telegram, reminders.state.value.channel)
    }

    @Test
    fun `before the choice is read none is marked and none can be pressed`() {
        show { RemindersScreen(data, nav) }
        says("The choice is not read yet."); compose.onNodeWithText("Telegram only", substring = true).assertIsNotEnabled()
    }

    @Test
    fun `Today keeps checking when the lookup overtakes the save`() {
        unfinished.add(Action("early", "preview.confirm", JsonObject(emptyMap())), "Dentist")
        show { TodayScreen(data, nav) }
        compose.onNodeWithText("was not saved", substring = true).assertDoesNotExist()
        laptop.next += done(FakeCalls.SAVED)
        compose.mainClock.advanceTimeBy(1_500)
        says("“Dentist” was saved.")
        assertTrue(laptop.sent.isEmpty())
    }

    @Test
    fun `what never reached the laptop is called not saved after a minute, and can be closed`() {
        unfinished.add(Action("never", "preview.confirm", JsonObject(emptyMap())), "Dentist")
        show { TodayScreen(data, nav) }
        silent("was not saved"); compose.mainClock.advanceTimeBy(90_000)
        compose.onNodeWithText("“Dentist” was not saved.", substring = true).performClick(); silent("“Dentist”")
    }

    @Test
    fun `Today says what is not known, asks once more and then how it ended`() {
        unfinished.add(Action("id-1", "preview.confirm", JsonObject(emptyMap())), "Dentist")
        laptop.next += done(FakeCalls.SAVED)
        show { TodayScreen(data, nav) }
        says("“Dentist” was saved."); assertEquals(listOf("id-1"), laptop.looked); assertTrue(laptop.sent.isEmpty())
        compose.onNodeWithText("“Dentist” was saved.", substring = true).performClick(); silent("“Dentist”")
        press("Add"); assertEquals(listOf("schedule/new"), nav.opened)
    }

    @Test
    fun `Today says that the phone may not ring and what is not sent`() {
        reminders.state.value = RemindersState(Channel.PhoneFirst, missing = setOf(Missing.NoPermission), unsent = listOf(Unsent(false, "Team call", OffsetDateTime.parse("2027-03-04T09:31:00+05:30"))))
        show { TodayScreen(data, nav) }
        says("Waiting to sync: Later for Team call, 9:31 AM")
        compose.onNodeWithText("This phone may not ring.", substring = true).performClick(); assertEquals(listOf("settings/reminders"), nav.opened)
    }

    // -- after the review ------------------------------------------------------------------------------------------------

    @Test
    fun `a saved setting is still saved after the end of the app`() {
        val handle = SavedStateHandle()
        fun model() = SettingModel(handle, Changes(laptop, unfinished, reminders), data)
        model().run { choose("usual_minutes", JsonPrimitive(30)); preview(4, "Usual length"); compose.waitForIdle(); change.confirm(); compose.waitForIdle() }
        model().change.state.let { assertEquals("settings", it.saved!!.outcome); assertEquals(march.clock.now(), it.savedAt) }
    }

    @Test
    fun `a service that does not run has its own sentence, before and after Confirm`() {
        val away = Sent.Unknown(Problem.ServiceAway)
        form(LocalDate.of(2027, 3, 9)); field.performTextInput("Dentist")
        compose.onNodeWithText("Time").performScrollTo().performClick(); press("Done")
        laptop.next += away
        press("Preview"); says("its app service is unavailable. Your entries stay here.")
        press("Preview"); laptop.next += listOf(away, away, away)
        compose.onNodeWithText("Confirm").performScrollTo().performClick()
        says("its service for the app does not run. The phone tries again by itself."); says("I don’t know yet whether this was saved."); silent("Nothing was saved")
    }

    @Test
    fun `what the laptop says about the entries is shown, and pasted spaces become ordinary ones`() {
        laptop.next += Sent.NotSent(Problem.Unexpected, "invalid_parameter", "text: a sign is not allowed")
        form(); field.performTextInput("Dentist\u00a0tomorrow\t4 pm"); press("Preview")
        laptop.sent.single().same("""{"text":"Dentist tomorrow 4 pm"}"""); says("text: a sign is not allowed"); silent("The laptop reports an error")
    }

    @Test
    fun `a lunar schedule without the choice of the months says where to choose`() {
        laptop.next += FakeCalls.refused("needs_choice", "Choose how the lunar months are named: repeat.convention. Settings has no choice yet.")
        form(); field.performTextInput("Puja"); press("Preview")
        says("Settings, Lunar months. Then press Preview again. Your entries stay here."); silent("repeat.convention")
    }

    @Test
    fun `a skipped and a moved date can go back, on the page of the schedule`() {
        fun at(text: String) = OffsetDateTime.parse("2027-03-${text}:00+05:30")
        val base = changeable(march)
        val some = object : Repository by base {
            override fun schedules() = base.schedules().map { all ->
                all.copy(data = all.data!!.copy(schedules = all.data!!.schedules.map { if (it.title != "Walk") it else it.copy(changed = listOf(
                    ChangedDate(ChangedKind.Skipped, at("06T17:30"), at("06T17:30")), ChangedDate(ChangedKind.Moved, at("09T17:30"), at("08T17:30")),
                )) }))
            }
        }
        show { ScheduleScreen(AppData(some, FakeConnections(), FakePhoneChoices(), march.clock, laptop), nav, "Walk", null) }
        list("Bring back Mon, 8 Mar, 5:30 PM"); says("Now Tue, 9 Mar, 5:30 PM"); says("skipped")
        compose.onNodeWithText("Bring back Sat, 6 Mar, 5:30 PM", substring = true).performClick()
        laptop.sent.single().run { assertEquals("date.restore", kind); same("""{"schedule_id":"Walk","starts":"2027-03-06T17:30:00+05:30"}""") }
    }

    @Test
    fun `a phone that was stopped says it on Today and on its page, and an entry without a title has a word`() {
        reminders.state.value = RemindersState(
            Channel.PhoneFirst, missing = setOf(Missing.NotConfirmed), stopped = true, unsent = listOf(Unsent(true, "", OffsetDateTime.parse("2027-03-04T09:31:00+05:30"))),
        )
        var today by mutableStateOf(true)
        show { if (today) TodayScreen(data, nav) else RemindersScreen(data, nav) }
        says("Reminders do not ring on this phone until the laptop answers again."); says("Done for a reminder, 9:31 AM"); silent("may not ring")
        today = false
        says("Reminders do not ring on this phone until the laptop answers again."); silent("has not confirmed the reminders")
    }

    @Test
    fun `forgetting says what is lost, shows that it works and takes no second tap`() {
        val gate = CompletableDeferred<Unit>()
        var asked = 0
        val slow = object : Connections by FakeConnections() { override suspend fun forgetToken() { asked++; gate.await() } }
        reminders.state.value = RemindersState(Channel.PhoneFirst, unsent = listOf(Unsent(true, "Yoga", march.clock.now()), Unsent(false, "Walk", march.clock.now())))
        show { ConnectionScreen(AppData(data.repository, slow, FakePhoneChoices(), march.clock, laptop), nav) }
        compose.onNodeWithText("Forget the token", substring = true).performScrollTo().performClick()
        says("The laptop does not have 2× Done or Later from this phone yet. That is lost.")
        compose.onNodeWithText("Forget").performClick()
        says("Telling the laptop, then removing the token"); silent("Forget the token"); assertEquals(1, asked)
        gate.complete(Unit)
    }

    @Test
    @Config(qualifiers = "+w320dp-h800dp")
    fun `no page is cut at 320 dp and 200 percent, in each language`() {
        var page by mutableStateOf(0)
        var language by mutableStateOf(Language.English)
        val draft = Draft("Walk", LocalDate.of(2027, 3, 31), repeat = RepeatDraft(RepeatKind.Monthly, days = setOf(31), ends = Ends.On))
        val lunar = Draft("Puja", repeat = RepeatDraft(RepeatKind.Lunar, paksha = "both", month = "kartika"))
        reminders.state.value = RemindersState(Channel.Both, armed = 4, missing = Missing.entries.toSet())
        laptop.next += done(preview("move", "Walk", null, overlaps = """[{"title":"Call","starts":"2027-03-05T16:10:00+05:30","new_starts":"2027-03-05T16:00:00+05:30"}]"""))
        compose.setContent {
            CompositionLocalProvider(
                LocalChanges provides Changes(laptop, unfinished, reminders),
                LocalDensity provides Density(LocalDensity.current.density, 2f),
            ) {
                DincharyaTheme(false, language) {
                    key(page) {
                        when (page) {
                            0 -> FormScreen(data, nav, null, LocalDate.of(2027, 3, 9))
                            1, 2 -> Column(Modifier.verticalScroll(rememberScrollState())) { RepeatPage(if (page == 1) draft else lunar, LocalDate.of(2027, 3, 4), true, Needs.entries) {} }
                            3 -> RemindersScreen(data, nav)
                            4 -> SettingScreen(data, nav, "lunar")
                            5 -> ScheduleScreen(data, nav, "Walk", start)
                            6 -> TodayScreen(data, nav)
                        }
                    }
                }
            }
        }
        for (one in Language.entries) for (number in 0..6) { language = one; page = number; compose.waitForIdle(); compose.assertReadable() }
        language = Language.Hindi; page = 5; compose.waitForIdle(); list("इसे छोड़ें")
        compose.onNodeWithText("इसे छोड़ें", substring = true).performClick(); says("फिर भी सेव करें"); compose.assertReadable()
    }
}
