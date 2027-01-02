package app.dincharya.ui.calendar

import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.mutableStateOf
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.test.assertIsSelected
import androidx.compose.ui.test.assertCountEquals
import androidx.compose.ui.test.hasContentDescription
import androidx.compose.ui.test.hasScrollAction
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.onRoot
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollToNode
import androidx.compose.ui.test.performTouchInput
import androidx.compose.ui.test.swipeLeft
import androidx.compose.ui.test.swipeRight
import androidx.compose.ui.unit.Density
import app.dincharya.data.Agenda
import app.dincharya.data.FakeRepository
import app.dincharya.data.Loaded
import app.dincharya.data.PanchangDay
import app.dincharya.data.PanchangMonth
import app.dincharya.data.Problem
import app.dincharya.data.Repository
import app.dincharya.ui.CalendarView
import app.dincharya.ui.Language
import app.dincharya.ui.March
import app.dincharya.ui.Recorder
import app.dincharya.ui.assertReadable
import app.dincharya.ui.dataOf
import app.dincharya.ui.show
import app.dincharya.ui.theme.DincharyaTheme
import java.time.LocalDate
import java.time.YearMonth
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.flow.flowOf
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertEquals
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

@RunWith(RobolectricTestRunner::class)
class CalendarScreenTest {
    @get:Rule
    val compose = createComposeRule()
    private val nav = Recorder()

    private fun start(view: CalendarView, date: String?, repository: Repository = FakeRepository()) =
        compose.show { CalendarScreen(dataOf(repository), nav, view, date?.let(LocalDate::parse)) }
    private fun day(date: String?, repository: Repository = FakeRepository()) = start(CalendarView.Day, date, repository)
    private fun says(text: String) = compose.onNodeWithText(text, substring = true).assertExists()
    private fun silent(text: String) = compose.onNodeWithText(text, substring = true).assertDoesNotExist()
    private fun far(text: String) = compose.onNode(hasScrollAction()).performScrollToNode(hasText(text, substring = true))

    private fun nowhere(amount: String) =
        compose.onAllNodes(hasText(amount, substring = true) or hasContentDescription(amount, substring = true), useUnmergedTree = true).assertCountEquals(0)
    private fun rent() = FakeRepository().let { base ->
        object : Repository by base {
            override fun agenda(from: LocalDate, to: LocalDate) = base.agenda(from, to).map { it.copy(data = it.data?.copy(appointments = it.data!!.appointments.map { one -> one.copy(title = "Pay Rent ₹36,000") })) }
        }
    }

    @Test
    fun `a typed amount is hidden in the day and in the week`() {
        val view = mutableStateOf(CalendarView.Day)
        val data = dataOf(rent(), showAmounts = false)
        compose.show { CalendarScreen(data, nav, view.value, null) }
        far("Rent ₹ ••••"); nowhere("36,000")
        view.value = CalendarView.Week
        far("Rent ₹ ••••"); nowhere("36,000")
    }

    @Test
    fun `a day says the exact number behind its dots`() {
        day("2027-02-09")
        says("Tuesday, today · 3 appointments")
    }

    @Test
    fun `the signs of the month are explained until the owner closes that`() {
        start(CalendarView.Month, null)
        far("Diamond: a festival"); says("three or more")
        compose.onNodeWithText("What do the signs mean?").performClick()
        silent("Diamond: a festival")
        compose.onNodeWithText("What do the signs mean?").performClick()
        says("Diamond: a festival")
    }

    @Test
    fun `a day has its sun, its lunar month and its appointments`() {
        day("2027-02-09")
        says("Tuesday, today"); says("Shukla Tritiya at sunrise"); says("Magha (Purnimanta) · New Delhi · Indian time")
        says("Sunrise 7:04 AM"); says("Sunset 6:06 PM"); says("next topic Matrices")
        far("Dentist")
        compose.onNodeWithText("4:00 PM to 4:45 PM, Dentist").performClick()
        assertEquals(listOf("schedule/5b0e6c1e-0000-4000-8000-000000000004?starts=2027-02-09T16%3A00%2B05%3A30"), nav.opened)
    }

    @Test
    fun `an uncertain Tithi is not named`() {
        day("2027-02-20")
        says("Uncertain. The Tithi changes too close to sunrise to name one."); says("Lunar month uncertain"); silent("at sunrise")
    }

    @Test
    fun `a festival has its tradition and its source`() {
        day("2027-03-06")
        says("Maha Shivaratri"); says("Delhi · IMD Rashtriya Panchang, Drik Panchang"); says("Krishna Chaturdashi begins at 12:04 PM")
    }

    @Test
    fun `without the Panchang the appointments stay`() {
        val base = FakeRepository()
        day("2027-02-09", object : Repository by base {
            override fun panchangDay(date: LocalDate): Flow<Loaded<PanchangDay>> = flowOf(Loaded(problem = Problem.CalendarAway))
        })
        says("Tithi and sunrise are not available now."); says("Dentist"); silent("Sunrise"); silent("could not be read")
    }

    @Test
    fun `a week and a month without the Panchang say so`() {
        val base = FakeRepository()
        val view = mutableStateOf(CalendarView.Week)
        val data = dataOf(object : Repository by base {
            override fun panchangMonth(month: YearMonth): Flow<Loaded<PanchangMonth>> = flowOf(Loaded(problem = Problem.CalendarAway))
        })
        compose.show { CalendarScreen(data, nav, view.value, null) }
        says("Tithi and sunrise are not available now."); silent("could not be read")
        view.value = CalendarView.Month
        far("Tithi and sunrise are not available now."); says("Tuesday 9 February, today, 3 appointments"); silent("could not be read")
    }

    @Test
    fun `no number of appointments is said before they are read, and none is a number`() {
        val repository = mutableStateOf<Repository>(FakeRepository("agenda.empty"))
        compose.show { CalendarScreen(dataOf(repository.value), nav, CalendarView.Month, LocalDate.of(2027, 2, 1)) }
        says("Sunday 21 February, Krishna Pratipada, no appointments")
        val base = FakeRepository()
        repository.value = object : Repository by base {
            override fun agenda(from: LocalDate, to: LocalDate): Flow<Loaded<Agenda>> = flowOf(Loaded(problem = Problem.NotReachable))
        }
        compose.onNodeWithText("Sunday 21 February, Krishna Pratipada").assertExists()
        says("The appointments of these days were not saved on the phone.")
    }

    @Test
    fun `offline a day without saved appointments is not a free day`() {
        val base = FakeRepository(saved = true, problem = Problem.NotReachable)
        day("2027-03-20", base)                                          // the moons of March are saved, its second half is not
        says("Offline · as of 7:05 AM"); says("Shukla Trayodashi at sunrise"); silent("No appointments")
        says("The appointments of these days were not saved on the phone.")
        compose.onNodeWithText("Try again").performClick()
        assertEquals(1, base.refreshed)
    }

    @Test
    fun `offline with nothing saved the way to other views stays`() {
        day("2027-02-09", FakeRepository(problem = Problem.NotReachable))
        says("This was not saved on the phone."); says("All schedules")
        compose.onNodeWithText("Month").performClick()
        assertEquals(listOf("calendar/month/2027-02"), nav.replaced)
    }

    @Test
    fun `an unreadable answer says so once`() {
        day("2027-02-09", FakeRepository(problem = Problem.Unexpected))
        says("The laptop answered, but this could not be read.")
    }

    @Test
    fun `a day without entries says so`() {
        day("2027-02-21", FakeRepository("agenda.empty"))
        says("No appointments.")
    }

    @Test
    fun `after the last planned day it is not planned yet, not free`() {
        day("2029-01-01", FakeRepository("agenda.empty"))
        says("Not planned yet. Dates are planned until 15 March 2028."); says("Monday, 2029"); silent("No appointments")
    }

    @Test
    fun `before 2020 nothing is asked`() {
        day("1950-01-26")
        says("No appointments are kept from before 2020.")
    }

    @Test
    fun `arrows, a swipe and the title change the day`() {
        day("2027-03-06")
        compose.onNodeWithContentDescription("Day before").performClick()
        compose.onNodeWithContentDescription("Day after").performClick()
        compose.onRoot().performTouchInput { swipeLeft() }
        compose.onRoot().performTouchInput { swipeRight() }
        compose.onNodeWithText("6 March", substring = true).performClick()
        assertEquals(listOf("2027-03-05", "2027-03-07", "2027-03-07", "2027-03-05", "2027-02-09").map { "calendar/day/$it" }, nav.replaced)
    }

    @Test
    fun `a week has seven days from Monday`() {
        start(CalendarView.Week, "2027-02-09")
        says("8–14 February"); says("2027, this week")
        compose.onNodeWithText("Week").assertIsSelected()
        compose.onNodeWithText("Tuesday 9 February, today, Shukla Tritiya").performClick()
        far("Sunday 14 February"); says("Sunday 14 February")
        assertEquals(listOf("calendar/day/2027-02-09"), nav.opened)
    }

    @Test
    fun `a week across two months, and its empty days`() {
        start(CalendarView.Week, "2027-03-31", FakeRepository("agenda.empty"))
        says("29 Mar – 4 Apr"); says("Monday 29 March, Krishna Saptami"); far("Thursday 1 April")
        compose.onNode(hasText("Thursday 1 April", substring = true) and hasText("nothing planned", substring = true)).assertExists()
    }

    @Test
    fun `a month shows moons, appointments and the lunar dates by name`() {
        start(CalendarView.Month, null)
        says("Tuesday 9 February, today, Shukla Tritiya, 3 appointments")
    }

    @Test
    fun `a Tithi at two sunrises has both dates, and a festival opens its day`() {
        start(CalendarView.Month, "2027-03-01")
        says("Thursday 4 March, Krishna Ekadashi"); says("Saturday 6 March, Krishna Trayodashi, Maha Shivaratri")
        far("3, 4 Mar"); says("at two sunrises"); far("checked date for Delhi"); says("checked date for Delhi")
        compose.onNode(hasText("Maha Shivaratri")).performClick()
        assertEquals(listOf("calendar/day/2027-03-06"), nav.opened)
    }

    @Test
    fun `an uncertain day of the month has no moon and is named as uncertain`() {
        start(CalendarView.Month, null)
        says("Saturday 20 February"); silent("Purnima"); far("Tithi uncertain"); compose.onNodeWithText("20 Feb").assertExists()
    }

    @Test
    fun `a year without a table says so`() {
        val base = FakeRepository("agenda.empty")
        val march = runBlocking { base.panchangMonth(YearMonth.of(2027, 3)).first().data!! }
        start(CalendarView.Month, "2029-03-01", object : Repository by base {
            override fun panchangMonth(month: YearMonth): Flow<Loaded<PanchangMonth>> =
                flowOf(Loaded(march.copy(month = month, days = march.days.map { it.copy(date = it.date.withYear(2029)) }, festivals = emptyList())))
        })
        far("No checked festival dates for 2029."); silent("Shivaratri")
    }

    @Test
    fun `the lunar dates come from the answer only`() {
        val months = listOf(2, 3).map { runBlocking { FakeRepository().panchangMonth(YearMonth.of(2027, it)).first().data!! } }
        assertEquals(
            listOf(listOf(2) to 26, listOf(6) to 30, listOf(17) to 11, listOf(20) to null, listOf(3, 4) to 26, listOf(6) to 28, listOf(8) to 30, listOf(18) to 11, listOf(22) to 15),
            months.flatMap(::lunarDates).map { row -> row.dates.map { it.dayOfMonth } to row.tithi },
        )
    }

    @Test
    fun `nothing is cut at 200 percent`() {
        val march = March()
        compose.show(Language.Hindi, 2f) { CalendarScreen(dataOf(march, march.clock), nav, CalendarView.Month, null) }
        compose.assertReadable(); far("पूर्णिमा"); compose.assertReadable()
    }

    @Test
    @Config(qualifiers = "+w320dp")
    fun `nothing is cut at 320 dp and 200 percent, in each language`() {
        val march = March()
        val shown = mutableStateOf(Language.English to CalendarView.Day)
        compose.setContent {
            CompositionLocalProvider(LocalDensity provides Density(LocalDensity.current.density, 2f)) {
                DincharyaTheme(false, shown.value.first) { CalendarScreen(dataOf(march, march.clock), nav, shown.value.second, null) }
            }
        }
        for (language in Language.entries) for (view in CalendarView.entries) { shown.value = language to view; compose.waitForIdle(); compose.assertReadable() }
    }

    @Test
    fun `a day and a week are not cut at 200 percent`() {
        val march = March()
        compose.show(Language.Hinglish, 2f) { CalendarScreen(dataOf(march, march.clock), nav, CalendarView.Week, null) }
        compose.assertReadable(); far("Dentist"); compose.assertReadable()
    }
}
