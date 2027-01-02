package app.dincharya.ui.dashboard

import androidx.compose.ui.test.assertCountEquals
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.hasContentDescription
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.hasScrollAction
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollToNode
import app.dincharya.core.IST
import app.dincharya.data.FakeRepository
import app.dincharya.data.Health
import app.dincharya.data.Loaded
import app.dincharya.data.Problem
import app.dincharya.data.Repository
import app.dincharya.data.Today
import app.dincharya.data.exampleClock
import app.dincharya.ui.Language
import app.dincharya.ui.March
import app.dincharya.ui.Recorder
import app.dincharya.ui.assertReadable
import app.dincharya.ui.dataOf
import app.dincharya.ui.show
import java.time.Clock
import java.time.Instant
import java.time.OffsetDateTime
import kotlinx.coroutines.flow.flowOf
import kotlinx.coroutines.flow.map
import org.junit.Assert.assertEquals
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

@RunWith(RobolectricTestRunner::class)
class TodayScreenTest {
    @get:Rule
    val compose = createComposeRule()
    private val nav = Recorder()

    private fun start(repository: Repository = FakeRepository(), clock: Clock = exampleClock) = compose.show { TodayScreen(dataOf(repository, clock), nav) }
    private fun says(text: String) = compose.onNodeWithText(text, substring = true).assertExists()
    private fun silent(text: String) = compose.onNodeWithText(text, substring = true).assertDoesNotExist()
    private fun far(text: String) = compose.onNode(hasScrollAction()).performScrollToNode(hasText(text, substring = true))

    @Test
    fun `the day, its moon, its appointments and the parts lead on`() {
        start()
        says("9 February"); says("Tuesday"); says("Shukla Tritiya at sunrise")
        silent("Shukla Tritiya from")                                    // it began before sunrise: it is named already
        says("Now 7:05 AM"); says("next topic Matrices")
        compose.onNodeWithText("4:00 PM to 4:45 PM, Dentist").performClick()
        for (part in listOf("Learning", "Routines", "Bills", "Reflection")) { far(part); compose.onNodeWithText(part, substring = true).performClick() }
        compose.onNodeWithContentDescription("Connected, as of 7:05 AM. Opens connection").performClick()
        assertEquals(
            listOf("schedule/5b0e6c1e-0000-4000-8000-000000000004?starts=2027-02-09T16%3A00%2B05%3A30", "area/learning", "area/routines", "area/bills", "area/reflection", "settings"), nav.opened,
        )
        silent("may not have arrived on")
    }

    private fun at(time: String) = Clock.fixed(OffsetDateTime.parse("2027-02-09T$time:00+05:30").toInstant(), IST)
    private fun changed(change: (Today) -> Today): Repository {
        val base = FakeRepository()
        return object : Repository by base { override fun today() = base.today().map { it.copy(data = change(it.data!!)) } }
    }

    @Test
    fun `the next entry is highlighted, with the time until then`() {
        start()
        compose.onNodeWithText("Next up, 7:30 AM, Yoga, in 25 min", substring = true).performClick()
        assertEquals(listOf("schedule/5b0e6c1e-0000-4000-8000-000000000001?starts=2027-02-09T07%3A30%2B05%3A30"), nav.opened)
    }

    @Test
    fun `Next up is visible as a word, not only for TalkBack`() {
        start()
        compose.onNodeWithText("Next up", useUnmergedTree = true).assertIsDisplayed()
        compose.onNodeWithText("Connected", useUnmergedTree = true).assertIsDisplayed()
    }

    @Test
    fun `saved data is not called connected before the laptop answered`() {
        start(FakeRepository(saved = true))
        compose.onNodeWithContentDescription("Checking, as of 7:05 AM. Opens connection").assertExists()
    }

    @Test
    fun `what is running is now, not next`() {
        start(clock = at("16:10"))
        says("Running now, 4:00 PM, Dentist"); silent("Next up, ")
    }

    @Test
    fun `what is done or left out is not next, and done is not over`() {
        start(changed { it.copy(appointments = it.appointments!!.mapIndexed { i, one -> if (i == 0) one.copy(done = true) else if (i == 1) one.copy(cancelled = true) else one }) })
        says("Next up, 6:00 PM, Algebra"); says("Yoga, done"); says("Dentist, skipped"); silent("over")
    }

    @Test
    fun `after the last entry nothing is next`() {
        start(clock = at("22:00"))
        says("3 earlier today"); silent("Next up, "); silent("Running now")
    }

    @Test
    fun `a list that was cut leads to the whole day`() {
        start(changed { it.copy(more = true) })
        far("All appointments of today")
        compose.onNodeWithText("All appointments of today").performClick()
        assertEquals(listOf("calendar/day/2027-02-09"), nav.opened)
    }

    @Test
    fun `an overdue bill needs attention, and offline it says as of when`() {
        start(FakeRepository("health.trouble", saved = true, problem = Problem.NotReachable))
        says("1 reminder may not have arrived · as of 7:05 AM"); says("1 date on hold · as of 7:05 AM"); silent("Reminders are stopped")
        compose.onNodeWithText("Electricity was due 4 days ago · as of 7:05 AM").performClick()
        assertEquals(listOf("area/bills"), nav.opened)
    }

    @Test
    fun `a typed amount does not appear when amounts are hidden, in text or for TalkBack`() {
        val typed = changed {
            it.copy(
                appointments = it.appointments!!.map { one -> one.copy(title = "Pay Rent ₹36,000") },
                bills = it.bills.copy(open = it.bills.open.map { bill -> bill.copy(name = "Rent ₹36,000") }, coming = it.bills.coming.map { bill -> bill.copy(name = "Maid ₹4,500") }),
            )
        }
        compose.show { TodayScreen(dataOf(typed, showAmounts = false), nav) }
        fun nothing() {
            for (amount in listOf("36,000", "4,500")) {
                compose.onAllNodes(hasText(amount, substring = true) or hasContentDescription(amount, substring = true), useUnmergedTree = true).assertCountEquals(0)
            }
        }
        says("Rent ₹ •••• was due 4 days ago"); nothing()
        far("Bills"); nothing()
    }

    @Test
    fun `a status that was not read is not called healthy`() {
        val base = FakeRepository()
        start(object : Repository by base { override fun health() = flowOf(Loaded<Health>(problem = Problem.Unexpected)) })
        says("Reminder status: not read yet")
    }

    @Test
    fun `what is over is one line, and opens`() {
        start(clock = Clock.fixed(Instant.parse("2027-02-09T11:45:00Z"), IST))         // 5:15 PM
        says("Now 5:15 PM"); silent("Yoga, over")
        compose.onNodeWithText("2 earlier today").performClick()
        says("7:30 AM to 8:00 AM, Yoga, over")
    }

    @Test
    fun `no appointments, and no parts that are off`() {
        start(FakeRepository("dashboard.empty"))
        says("No appointments today.")
    }

    @Test
    fun `a part that is off has no line`() {
        start(FakeRepository("dashboard.parts-off"))
        for (part in listOf("Learning", "Routines", "Bills", "Reflection")) silent(part)
        says("Dentist")
    }

    @Test
    fun `without the Panchang the appointments stay`() {
        start(FakeRepository("dashboard.no-panchang"))
        says("Tithi and sunrise are not available now."); says("Dentist"); silent("Sunset")
    }

    @Test
    fun `no saved list for today is not a free day`() {
        val base = FakeRepository(saved = true, problem = Problem.NotReachable)
        start(object : Repository by base {
            override fun today() = base.today().map { it.copy(data = it.data!!.copy(appointments = null)) as Loaded<Today> }
        })
        says("No saved list for today."); silent("No appointments"); says("Offline · as of 7:05 AM")
    }

    @Test
    fun `offline with nothing saved offers to try again`() {
        val away = FakeRepository(problem = Problem.NotReachable)
        start(away)
        says("This was not saved on the phone.")
        compose.onNodeWithText("Try again").performClick()
        assertEquals(1, away.refreshed)
        compose.onNodeWithContentDescription("Offline. Opens connection").assertIsDisplayed()
    }

    @Test
    fun `an unreadable answer keeps the saved day`() {
        start(FakeRepository(saved = true, problem = Problem.Unexpected))
        says("The laptop answered, but this could not be read."); says("Dentist"); silent("Offline · as of")
    }

    @Test
    fun `loading shows nothing at first, then the grey lines`() {
        compose.mainClock.autoAdvance = false
        start(FakeRepository(loading = true))
        compose.onNodeWithTag("loading").assertDoesNotExist()
        compose.mainClock.advanceTimeBy(400)
        compose.onNodeWithTag("loading").assertExists()
    }

    @Test
    fun `a missing token leads to the connection`() {
        start(FakeRepository(problem = Problem.NotConnected))
        compose.onNodeWithText("Connect").performClick()
        assertEquals(listOf("settings/connection"), nav.opened)
    }

    @Test
    fun `what needs attention stands above the list and opens the status`() {
        start(FakeRepository("health.trouble"))
        says("Reminders are stopped. See Settings."); says("1 date on hold"); says("Approval ends on 12 Feb")
        compose.onNodeWithText("1 reminder may not have arrived").performClick()
        assertEquals(listOf("settings/status"), nav.opened)
    }

    @Test
    @Config(qualifiers = "+w320dp")
    fun `nothing is cut at 320 dp and 200 percent, in Hindi too`() {
        compose.show(Language.Hindi, 2f) { March().let { TodayScreen(dataOf(it, it.clock), nav) } }
        compose.assertReadable()
        far("चिंतन")
        compose.assertReadable()
    }
}
