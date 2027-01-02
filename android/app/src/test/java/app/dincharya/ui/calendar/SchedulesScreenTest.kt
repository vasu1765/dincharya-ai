package app.dincharya.ui.calendar

import androidx.compose.ui.test.assertCountEquals
import androidx.compose.ui.test.hasContentDescription
import androidx.compose.ui.test.hasScrollAction
import androidx.compose.ui.test.hasSetTextAction
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollToNode
import androidx.compose.ui.test.performTextInput
import app.dincharya.data.FakeRepository
import app.dincharya.data.Problem
import app.dincharya.data.Repository
import app.dincharya.ui.Language
import app.dincharya.ui.March
import app.dincharya.ui.Recorder
import app.dincharya.ui.assertReadable
import app.dincharya.ui.dataOf
import app.dincharya.ui.show
import java.time.LocalDate
import kotlinx.coroutines.flow.map
import org.junit.Assert.assertEquals
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

@RunWith(RobolectricTestRunner::class)
class SchedulesScreenTest {
    @get:Rule
    val compose = createComposeRule()
    private val nav = Recorder()

    private fun all(repository: Repository = FakeRepository()) = compose.show { SchedulesScreen(dataOf(repository), nav) }
    private fun one(number: Int, repository: Repository = FakeRepository()) =
        compose.show { ScheduleScreen(dataOf(repository), nav, "5b0e6c1e-0000-4000-8000-%012d".format(number)) }
    /** The example answer ends before the 40 days that the screen asks for. */
    private val knowing8to14February = object : Repository by FakeRepository() {
        override fun agenda(from: LocalDate, to: LocalDate) = FakeRepository().agenda(LocalDate.of(2027, 2, 8), LocalDate.of(2027, 2, 14))
    }
    private fun says(text: String) = compose.onNodeWithText(text, substring = true).assertExists()
    private fun silent(text: String) = compose.onNodeWithText(text, substring = true).assertDoesNotExist()
    private fun far(text: String) = compose.onNode(hasScrollAction() and !hasSetTextAction()).performScrollToNode(hasText(text, substring = true))

    private fun nowhere(amount: String) =
        compose.onAllNodes(hasText(amount, substring = true) or hasContentDescription(amount, substring = true), useUnmergedTree = true).assertCountEquals(0)
    private val rent = object : Repository by FakeRepository() {
        override fun schedules() = FakeRepository().schedules().map { it.copy(data = it.data!!.copy(schedules = it.data!!.schedules.map { one -> one.copy(title = "Pay Rent ₹36,000") })) }
    }

    @Test
    fun `a typed amount is hidden in the list`() {
        compose.show { SchedulesScreen(dataOf(rent, showAmounts = false), nav) }
        compose.onAllNodes(hasText("Rent ₹ ••••", substring = true))[0].assertExists(); nowhere("36,000")
    }

    @Test
    fun `a typed amount is hidden in the title of a schedule`() {
        compose.show { ScheduleScreen(dataOf(rent, showAmounts = false), nav, "5b0e6c1e-0000-4000-8000-000000000001") }
        says("Rent ₹ ••••"); nowhere("36,000")
    }

    @Test
    fun `a long name is not cut at 200 percent`() {
        val long = "Collect the corrected certificates from the university office with both copies"
        val base = March()
        val march = object : Repository by base {
            override fun schedules() = base.schedules().map { it.copy(data = it.data!!.copy(schedules = it.data!!.schedules.map { one -> one.copy(title = long) })) }
        }
        compose.show(text = 2f) { ScheduleScreen(dataOf(march, base.clock), nav, "Walk") }
        says(long); compose.assertReadable()
    }

    @Test
    fun `the next date comes first, in groups`() {
        all()
        says("This week"); says("Next today · 15 min before"); says("Today · 1 day before, 1 h before")
        for (text in listOf("परिवार को फ़ोन", "Later", "Next Wed, 17 Feb · 1 h before", "Paused", "Swimming", "No date planned yet", "no reminder")) far(text)
        far("Car insurance")
        compose.onNodeWithText("Car insurance", substring = true).performClick()
        assertEquals(1, nav.opened.size)
    }

    @Test
    fun `the field filters by title`() {
        all()
        compose.onNode(hasSetTextAction()).performTextInput("pay the")
        says("Pay the rent"); says("Pay the electricity bill"); silent("Yoga"); silent("Paused")
        compose.onNode(hasSetTextAction()).performTextInput("x")
        says("No title contains")
    }

    @Test
    fun `an empty list has an example for Telegram`() {
        all(FakeRepository("schedules.empty"))
        says("No schedules yet."); says("Schedule Walk every day at 6:30 AM")
    }

    @Test
    fun `offline the saved list stays`() {
        all(FakeRepository(saved = true, problem = Problem.NotReachable))
        says("Offline · as of 7:05 AM"); says("Yoga")
    }

    @Test
    fun `a schedule has its reminders and the result of yesterday`() {
        one(1, knowing8to14February)
        says("Every day at 7:30 AM"); says("7:30 AM to 8:00 AM"); says("Today, 7:30 AM"); says("15 min before")
        compose.onNode(hasText("Yesterday") and hasText("Done · sent")).assertExists()
        far("use /rules in Telegram"); says("Yoga: 1 of 5 days this week")
        compose.onNodeWithText("Yoga: 1 of 5", substring = true).performClick()
        assertEquals(listOf("area/routines"), nav.opened)
    }

    @Test
    fun `done yesterday is said only when Done was pressed`() {
        one(1, object : Repository by knowing8to14February {
            override fun agenda(from: LocalDate, to: LocalDate) = knowing8to14February.agenda(from, to).map { answer ->
                answer.copy(data = answer.data!!.copy(appointments = answer.data!!.appointments.map { it.copy(done = false) }))
            }
        })
        compose.onNode(hasText("Yesterday") and hasText("Sent")).assertExists()
    }

    @Test
    fun `a date that was left out or moved is named`() {
        one(1, object : Repository by knowing8to14February {
            override fun agenda(from: LocalDate, to: LocalDate) = knowing8to14February.agenda(from, to).map { answer ->
                answer.copy(data = answer.data!!.copy(appointments = answer.data!!.appointments.map {
                    when (it.starts.dayOfMonth) { 11 -> it.copy(cancelled = true); 12 -> it.copy(starts = it.starts.withHour(9)); else -> it }
                }))
            }
        })
        says("Changed dates"); says("Thu, 11 Feb"); says("skipped"); says("at 9:30 AM instead of 7:30 AM")
    }

    @Test
    fun `dates that are not known are not called unchanged`() {
        one(1, FakeRepository(saved = true, problem = Problem.NotReachable))          // the longer range is not among the saved ones
        says("Yesterday and changed dates are not available now.")
    }

    @Test
    fun `of a paused schedule only the title is known`() {
        one(9)
        says("Swimming"); says("Paused"); silent("Next"); silent("not available")
    }

    @Test
    fun `a schedule that is gone leads to the others`() {
        one(99)
        says("This schedule was changed or cancelled."); says("Yoga")
    }

    @Test
    @Config(qualifiers = "+w320dp")
    fun `nothing is cut at 320 dp and 200 percent`() {
        val march = March()
        compose.show(Language.Hindi, 2f) { ScheduleScreen(dataOf(march, march.clock), nav, "Walk") }
        compose.assertReadable(); far("/rules"); compose.assertReadable()
    }

    @Test
    @Config(qualifiers = "+w320dp")
    fun `the list is not cut at 320 dp and 200 percent`() {
        val march = March()
        compose.show(Language.Hinglish, 2f) { SchedulesScreen(dataOf(march, march.clock), nav) }
        compose.assertReadable(); far("Piano"); compose.assertReadable()
    }
}
