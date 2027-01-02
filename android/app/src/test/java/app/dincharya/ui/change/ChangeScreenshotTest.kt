package app.dincharya.ui.change

import android.content.Context
import androidx.compose.material3.Surface
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.test.hasAnyDescendant
import androidx.compose.ui.test.hasClickAction
import androidx.compose.ui.test.hasScrollAction
import androidx.compose.ui.test.hasSetTextAction
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.isRoot
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.onRoot
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollToNode
import androidx.compose.ui.test.performTextInput
import androidx.compose.ui.unit.Density
import androidx.test.core.app.ApplicationProvider
import app.dincharya.change.Changes
import app.dincharya.change.Channel
import app.dincharya.change.LocalChanges
import app.dincharya.change.Missing
import app.dincharya.change.RemindersState
import app.dincharya.change.Unfinished
import app.dincharya.change.Unsent
import app.dincharya.data.AppData
import app.dincharya.data.FakeCalls
import app.dincharya.data.FakeCalls.Companion.done
import app.dincharya.data.FakeCalls.Companion.preview
import app.dincharya.data.FakeConnections
import app.dincharya.data.FakePhoneChoices
import app.dincharya.data.Repository
import app.dincharya.ui.Language
import app.dincharya.ui.March
import app.dincharya.ui.Recorder
import app.dincharya.ui.assertPicture
import app.dincharya.ui.assistant.AssistantScreen
import app.dincharya.ui.calendar.ScheduleScreen
import app.dincharya.ui.dashboard.TodayScreen
import app.dincharya.ui.settings.ConnectionScreen
import app.dincharya.ui.settings.SettingsScreen
import app.dincharya.ui.theme.DincharyaTheme
import java.time.LocalDate
import java.time.OffsetDateTime
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

/** The pages of docs/engineering/m12/screens.html, without the bar. */
@RunWith(RobolectricTestRunner::class)
@Config(qualifiers = "+w360dp-h760dp")
class ChangeScreenshotTest {
    @get:Rule
    val compose = createComposeRule()
    private val nav = Recorder()
    private val laptop = FakeCalls()
    private val march = March()
    private val reminders = FakeReminders(RemindersState(
        Channel.PhoneFirst, "Call the plumber", OffsetDateTime.parse("2027-03-04T13:00:00+05:30"), 41, OffsetDateTime.parse("2027-03-04T12:10:00+05:30"),
        listOf(Unsent(true, "Team call", OffsetDateTime.parse("2027-03-04T09:31:00+05:30"))), setOf(Missing.BatteryLimited),
    ))
    private val unfinished = Unfinished(ApplicationProvider.getApplicationContext<Context>().getSharedPreferences("changes", 0))
    private val data = data(changeable(march))
    private fun data(repository: Repository) = AppData(repository, FakeConnections(), FakePhoneChoices(), march.clock, laptop)

    private fun show(dark: Boolean = false, language: Language = Language.English, text: Float = 1f, page: @Composable () -> Unit) = compose.setContent {
        CompositionLocalProvider(LocalDensity provides Density(LocalDensity.current.density, text), LocalChanges provides Changes(laptop, unfinished, reminders)) {
            DincharyaTheme(dark, language) { Surface { page() } }
        }
    }
    private fun form(dark: Boolean = false, language: Language = Language.English, text: Float = 1f, date: LocalDate? = null) = show(dark, language, text) { FormScreen(data, nav, null, date) }
    private fun type(text: String) = compose.onNode(hasSetTextAction()).performTextInput(text)
    private fun press(text: String) = compose.onNode(hasText(text, substring = true) and hasClickAction()).performClick()
    private fun picture(name: String) = compose.onRoot().assertPicture("change-$name")

    private val overlaps = """[{"title":"Call the bank","starts":"2027-03-05T16:15:00+05:30","ends":"2027-03-05T16:45:00+05:30","new_starts":"2027-03-05T16:00:00+05:30"},
        {"title":"Team call","starts":"2027-03-05T16:20:00+05:30","ends":"2027-03-05T16:50:00+05:30","new_starts":"2027-03-05T16:00:00+05:30"}]"""

    @Test fun formEmpty() { form(); picture("form-empty") }
    @Test fun formFilled() { form(dark = true, date = LocalDate.of(2027, 3, 5)); type("Dentist"); press("Preview"); picture("form-missing-dark") }
    @Test fun formHindi() { form(language = Language.Hindi); type("Dentist tomorrow 4 pm"); laptop.next += FakeCalls.offline; press("जाँचें"); picture("form-offline-hindi") }
    @Test @Config(qualifiers = "+w320dp-h1100dp") fun formLarge() { form(text = 2f); picture("form-200-narrow") }
    @Test @Config(qualifiers = "+h1100dp") fun weekly() { form(); press("Repeats"); press("Every week"); compose.onNodeWithContentDescription("Monday").performClick(); picture("repeat-weekly") }
    @Test @Config(qualifiers = "+h2000dp") fun monthly() { form(dark = true); press("Repeats"); press("Every month"); compose.onNodeWithContentDescription("31").performClick(); picture("repeat-monthly-dark") }
    @Test @Config(qualifiers = "+h1900dp") fun lunar() { form(); press("Repeats"); press("On a lunar day"); press("Shukla"); press("Once a year"); picture("repeat-lunar") }
    @Test fun check() { form(); type("Dentist tomorrow 4 pm"); press("Preview"); picture("check") }
    @Test fun checkOverlaps() { form(dark = true); type("Dentist"); laptop.next += done(preview("create", "Dentist", FakeCalls.DENTIST, overlaps = overlaps)); press("Preview"); picture("check-overlaps-dark") }
    @Test @Config(qualifiers = "+w320dp-h1500dp") fun checkLarge() {
        form(language = Language.Hinglish, text = 2f); type("Dentist"); laptop.next += done(preview("create", "Dentist", FakeCalls.DENTIST, overlaps = overlaps)); press("Check karein"); picture("check-200-narrow-hinglish")
    }
    @Test fun unknown() {
        form(); type("Dentist tomorrow 4 pm"); press("Preview"); compose.waitForIdle()
        compose.mainClock.autoAdvance = false
        laptop.next += List(50) { FakeCalls.unknown }
        press("Confirm"); compose.mainClock.advanceTimeBy(500); picture("unknown")
    }
    @Test fun question() {
        form(); type("Dentist tomorrow at 4")
        laptop.next += done("""{"type":"question","text":"Is that 4 AM or 4 PM?","options":[{"label":"4 AM","choice":"c1"},{"label":"4 PM","choice":"c2"}]}""")
        press("Preview"); picture("question")
    }
    @Test fun mayNotRing() { reminders.state.value = reminders.state.value.copy(missing = setOf(Missing.NoPermission)); show { TodayScreen(data, nav) }; picture("today-may-not-ring") }
    @Test fun pause() { act("Pause"); picture("pause") }
    @Test fun skip() { act("Skip it", Language.Hindi, "इसे छोड़ें"); picture("skip-hindi") }
    private fun act(name: String, language: Language = Language.English, words: String = name) {
        show(language = language) { ScheduleScreen(data, nav, "Walk", OffsetDateTime.parse("2027-03-04T17:30:00+05:30")) }
        compose.onNode(hasScrollAction()).performScrollToNode(hasText(words, substring = true)); press(words)
    }
    @Test fun saved() { form(); type("Dentist tomorrow 4 pm"); press("Preview"); press("Confirm"); picture("saved") }
    @Test fun date() { form(); press("Date"); compose.onNode(isRoot() and hasAnyDescendant(hasText("Cancel"))).assertPicture("change-date") }
    @Test fun time() { form(); press("Time"); compose.onNode(isRoot() and hasAnyDescendant(hasText("Cancel"))).assertPicture("change-time") }
    @Test @Config(qualifiers = "+h1100dp") fun schedule() { show { ScheduleScreen(data, nav, "Walk", OffsetDateTime.parse("2027-03-04T17:30:00+05:30")) }; picture("schedule") }
    @Test fun cancel() { show(dark = true) { ScheduleScreen(data, nav, "Walk") }
        compose.onNode(hasScrollAction()).performScrollToNode(hasText("Cancel the schedule", substring = true)); press("Cancel the schedule"); picture("cancel-dark") }
    @Test @Config(qualifiers = "+h1000dp") fun reminders() { show { RemindersScreen(data, nav) }; picture("reminders") }
    @Test @Config(qualifiers = "+w320dp-h2000dp") fun remindersLarge() { show(true, Language.Hindi, 2f) { RemindersScreen(data, nav) }; picture("reminders-200-narrow-hindi-dark") }
    @Test @Config(qualifiers = "+h1300dp") fun settings() { show { SettingsScreen(data, nav) }; picture("settings") }
    @Test fun language() { show { SettingScreen(data, nav, "language") }; picture("setting-language") }
    @Test fun connection() { show { ConnectionScreen(data, nav) }; picture("connection") }
    @Test fun assistant() { show { AssistantScreen(data, nav, null) }; type("Move yoga to 8 AM tomorrow"); compose.onNodeWithContentDescription("Send").performClick(); picture("assistant") }
}
