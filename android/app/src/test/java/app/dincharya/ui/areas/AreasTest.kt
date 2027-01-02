package app.dincharya.ui.areas

import androidx.compose.runtime.Composable
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.onNodeWithTag
import app.dincharya.core.IST
import app.dincharya.core.today
import app.dincharya.data.AppData
import app.dincharya.data.BillDue
import app.dincharya.data.FakeConnections
import app.dincharya.data.FakePhoneChoices
import app.dincharya.data.FakeRepository
import app.dincharya.data.Problem
import app.dincharya.data.TodayBills
import app.dincharya.data.exampleClock
import app.dincharya.ui.Language
import app.dincharya.ui.Routes
import app.dincharya.ui.assertReadable
import app.dincharya.ui.bills.BillsScreen
import app.dincharya.ui.components.Part
import app.dincharya.ui.learning.GoalScreen
import app.dincharya.ui.learning.LearningScreen
import app.dincharya.ui.loaded
import app.dincharya.ui.reflection.ReflectionScreen
import app.dincharya.ui.routines.RoutineScreen
import app.dincharya.ui.routines.RoutinesScreen
import app.dincharya.ui.settings.ConnectionScreen
import app.dincharya.ui.settings.SettingsScreen
import app.dincharya.ui.settings.StatusScreen
import org.junit.Assert.assertEquals
import org.junit.Test
import org.robolectric.annotation.Config

/** The list of the parts, and what all screens of this package have in common: the states of DESIGN section 3 and section 7. */
class AreasTest : ScreenTest() {
    private fun screen(name: String, content: @Composable (AppData) -> Unit) = name to content
    private val screens: Map<String, @Composable (AppData) -> Unit> = mapOf(
        screen("areas") { AreasScreen(it, way) },
        screen("learning") { LearningScreen(it, way) },
        screen("goal") { GoalScreen(it, way, "1") },
        screen("routines") { RoutinesScreen(it, way) },
        screen("routine") { RoutineScreen(it, way, "1") },
        screen("bills") { BillsScreen(it, way) },
        screen("reflection") { ReflectionScreen(it, way) },
        screen("status") { StatusScreen(it, way) },
    )
    private val settings: Map<String, @Composable (AppData) -> Unit> = mapOf(
        screen("settings") { SettingsScreen(it, way) },
        screen("connection") { ConnectionScreen(it, way) },
    )

    private val both = listOf("Learning · Adhyayan", "Routines · Arogya", "Bills · Vittiya", "Reflection · Atma-Chintan")

    @Test
    fun `each part has its line and opens`() {
        show { AreasScreen(data(), way) }
        fact("Learning · Adhyayan", "2 topics due for revision")
        fact("Routines · Arogya", "This week: Yoga 1 of 5 · Walk 0 of 3")
        fact("Bills · Vittiya", "Electricity open since 5 Feb")
        fact("Reflection · Atma-Chintan", "Question at 9:30 PM")
        for (name in both) press(name)
        assertEquals(listOf(Routes.LEARNING, Routes.ROUTINES, Routes.BILLS, Routes.REFLECTION), way.opened)
    }

    @Test
    fun `both names in Hindi and Hinglish`() {
        show { AreasScreen(data(), way) }
        language = Language.Hindi
        says("पढ़ाई · अध्ययन", "रूटीन · आरोग्य", "बिल · वित्तीय", "चिंतन · आत्म-चिंतन")
        language = Language.Hinglish
        says("Padhai · Adhyayan", "Chintan · Atma-Chintan")
    }

    private fun bill(id: String, name: String, daysAgo: Long) = BillDue(id, name, id, day.minusDays(daysAgo).atTime(9, 0).atZone(IST).toOffsetDateTime())
    private val day = exampleClock.today()

    @Test
    fun `saved bills keep their time, and a typed amount is hidden`() {
        val rent = TodayBills(true, listOf(bill("1", "Rent ₹18,000", 3)), listOf(bill("2", "Internet", -1)))
        val saved = day.atTime(7, 5)
        var lines = emptyList<String?>()
        show {
            val example = loaded { FakeRepository().today() }.value.data ?: return@show
            val none = example.copy(bills = TodayBills(true, emptyList(), emptyList()))
            lines = example.copy(bills = rent).run { facts(Part.Bills, day, saved, hideAmounts = true) + facts(Part.Bills, day) } +
                none.facts(Part.Bills, day, saved) + none.facts(Part.Bills, day) +
                rent.overdue(day) + rent.overdue(day, saved, hideAmounts = true) + none.bills.overdue(day) +
                rent.copy(open = rent.open + bill("3", "Water", 1) + bill("4", "Gas", 0)).overdue(day)
        }
        compose.runOnIdle {}
        assertEquals(
            listOf(
                "Rent ₹ •••• open since 6 Feb", "Internet due tomorrow · as of 7:05 AM", "Rent ₹18,000 open since 6 Feb", "Internet due tomorrow",
                "No bill was open · as of 7:05 AM", "No bill is open.",
                "Rent ₹18,000 was due 3 days ago", "Rent ₹ •••• was due 3 days ago · as of 7:05 AM", null, "2 open bills are past their date",
            ),
            lines,
        )
    }

    @Test
    fun `a part that is off stays in the list`() {
        show { AreasScreen(data("dashboard.parts-off"), way) }
        for (name in both) fact(name, "Off")
    }

    @Test
    fun `offline shows saved data with its time, and nothing saved has a way out`() {
        for ((name, screen) in screens) {
            show { screen(data(FakeRepository(saved = true, problem = Problem.NotReachable))) }
            says("Offline · as of 7:05 AM")
            val away = FakeRepository(problem = Problem.NotReachable)
            show { screen(data(away)) }
            says("This was not saved on the phone. It needs the connection to the laptop.")
            press("Try again")
            assertEquals(name, 1, away.refreshed)
        }
    }

    @Test
    fun `an unreadable answer and a wrong token are named`() {
        for ((name, screen) in screens) {
            show { screen(data(FakeRepository(problem = Problem.Unexpected))) }
            says("The laptop answered, but this could not be read.")
            show { screen(data(FakeRepository(saved = true, problem = Problem.Unexpected))) }
            says("The laptop answered, but this could not be read.")
            silent("Offline")
            for (problem in listOf(Problem.TokenRefused, Problem.NotConnected)) {
                show { screen(data(FakeRepository(problem = problem))) }
                press("Connect")
                assertEquals(name, Routes.CONNECTION, way.opened.removeLast())
            }
        }
    }

    @Test
    fun `loading shows still lines`() {
        compose.mainClock.autoAdvance = false
        for (screen in screens.values) {
            show { screen(data(FakeRepository(loading = true))) }
            compose.mainClock.advanceTimeBy(500)
            compose.onNodeWithTag("loading").assertIsDisplayed()
        }
    }

    @Test
    fun `with 200 percent nothing is cut, and every control is 48 high`() = readable()

    @Test
    @Config(qualifiers = "+w320dp")
    fun `and the same on a narrow phone`() = readable()

    private fun readable() {
        val trouble = data(FakeRepository("health.trouble"), FakePhoneChoices(showAmounts = false), FakeConnections())
        show(text = 2f) {}
        for (each in Language.entries) for (screen in (screens + settings).values) for (data in listOf(data(), trouble)) {
            language = each
            show { screen(data) }
            compose.assertReadable()
        }
    }
}
