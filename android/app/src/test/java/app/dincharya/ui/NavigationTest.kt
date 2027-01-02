package app.dincharya.ui

import androidx.activity.ComponentActivity
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.assertIsNotDisplayed
import androidx.compose.ui.test.assertIsSelected
import androidx.compose.ui.test.hasClickAction
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.isHeading
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.unit.dp
import app.dincharya.ui.theme.DincharyaTheme
import java.time.LocalDate
import java.time.OffsetDateTime
import java.time.YearMonth
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner

/** DESIGN section 2: five entries that keep their place, Back, and every address. */
@RunWith(RobolectricTestRunner::class)
class NavigationTest {
    @get:Rule
    val compose = createAndroidComposeRule<ComponentActivity>()

    private lateinit var nav: Navigator

    /** Invented screens: each shows its address and keeps the navigator. */
    @Composable
    private fun Shown(navigator: Navigator, text: String) { nav = navigator; Text("screen $text") }

    private val screens = Screens(
        today = { Shown(it, "today") },
        calendar = { nav, view, date -> Shown(nav, "$view $date") },
        schedules = { Shown(it, "schedules") },
        schedule = { nav, id, starts -> Shown(nav, "schedule $id" + (starts?.let { " $it" } ?: "")) },
        form = { nav, id, date -> Shown(nav, "form $id $date") },
        assistant = { nav, text -> Shown(nav, "assistant $text") },
        areas = {
            Column(Modifier.verticalScroll(rememberScrollState())) {
                Shown(it, "areas")
                Text("above", Modifier.height(2_000.dp))
                Text("far below", Modifier.clickable {})
            }
        },
        learning = { Shown(it, "learning") },
        goal = { nav, id -> Shown(nav, "goal $id") },
        routines = { Shown(it, "routines") },
        routine = { nav, id -> Shown(nav, "routine $id") },
        bills = { Shown(it, "bills") },
        reflection = { Shown(it, "reflection") },
        settings = { Shown(it, "settings") },
        connection = { Shown(it, "connection") },
        status = { Shown(it, "status") },
        reminders = { Shown(it, "reminders") },
        setting = { nav, name -> Shown(nav, "setting $name") },
    )

    private fun start() = compose.setContent { DincharyaTheme { App(screens) } }
    private fun shows(text: String) = compose.onNodeWithText("screen $text").assertIsDisplayed()
    private fun entry(name: String) = compose.onNode(hasText(name) and hasClickAction())
    private fun press(name: String) = entry(name).performClick().assertIsSelected()
    private fun open(route: String) = compose.runOnIdle { assertTrue(nav.open(route)) }
    private fun back() = compose.runOnIdle { compose.activity.onBackPressedDispatcher.onBackPressed() }

    @Test
    fun `all five places open`() {
        compose.setContent { DincharyaTheme { App() } }
        for (name in listOf("Calendar", "Assistant", "Areas", "Settings", "Today")) {
            press(name)
            compose.onNode(hasText(name) and isHeading()).assertIsDisplayed()
        }
    }

    @Test
    fun `every address shows its screen`() {
        start()
        val day = LocalDate.of(2027, 3, 4)
        for ((route, text) in listOf(
            Routes.day(day) to "Day 2027-03-04", Routes.week(day) to "Week 2027-03-04",
            Routes.month(YearMonth.of(2027, 3)) to "Month 2027-03-01", Routes.SCHEDULES to "schedules",
            Routes.schedule("a/b 1") to "schedule a/b 1", Routes.LEARNING to "learning", Routes.goal("7") to "goal 7",
            Routes.ROUTINES to "routines", Routes.routine("8") to "routine 8", Routes.BILLS to "bills",
            Routes.REFLECTION to "reflection", Routes.CONNECTION to "connection", Routes.STATUS to "status",
            Routes.schedule("w", OffsetDateTime.parse("2027-03-04T17:30:00+05:30")) to "schedule w 2027-03-04T17:30+05:30",
            Routes.NEW_SCHEDULE to "form null null", Routes.newSchedule(day) to "form null 2027-03-04", Routes.changeSchedule("a/b") to "form a/b null",
            Routes.PHONE_REMINDERS to "reminders", Routes.setting("language") to "setting language",
        )) {
            open(route)
            shows(text)
            entry("Today").assertIsSelected()                            // it stays in the entry it was opened from
        }
    }

    @Test
    fun `back goes up, then to Today, then out`() {
        start()
        press("Areas")
        open(Routes.LEARNING)
        open(Routes.goal("7"))
        back(); shows("learning")
        back(); shows("areas")
        back(); shows("today"); entry("Today").assertIsSelected()
        back(); compose.waitForIdle(); assertTrue(compose.activity.isFinishing)
    }

    @Test
    fun `an entry keeps its screen, and pressing it again goes to its first one`() {
        start()
        press("Areas")
        open(Routes.BILLS)
        press("Today")
        open(Routes.schedule("1"))
        press("Areas"); shows("bills")
        press("Today"); shows("schedule 1")
        back(); shows("today")
        press("Areas"); press("Areas"); shows("areas")
    }

    @Test
    fun `an entry keeps its scroll position`() {
        start()
        press("Areas")
        compose.onNodeWithText("far below").performScrollTo().assertIsDisplayed()
        press("Settings")
        press("Areas")
        compose.onNodeWithText("far below").assertIsDisplayed()
        compose.onNodeWithText("screen areas").assertIsNotDisplayed()
    }

    @Test
    fun `another day takes the place of the present one`() {
        start()
        press("Calendar")
        shows("Month null")
        compose.runOnIdle { nav.replace("calendar/week/2027-03-04") }
        compose.runOnIdle { nav.replace("calendar/day/2027-03-05") }
        shows("Day 2027-03-05")
        back(); shows("today")
        press("Calendar"); shows("Day 2027-03-05")
        press("Calendar"); shows("Month null")
    }

    @Test
    fun `the first screen of an entry changes to that entry`() {
        start()
        open("settings"); shows("settings"); entry("Settings").assertIsSelected()
        open(Routes.assistant("Kal 5 baje? & more")); shows("assistant Kal 5 baje? & more")
        open("assistant"); shows("assistant null"); entry("Assistant").assertIsSelected()
        compose.runOnIdle { nav.back() }
        shows("today")
    }

    @Test
    fun `an address that this version does not know does nothing`() {
        start()
        for (route in listOf("", "area/money", "calendar/day/tomorrow", "calendar/month/2027-13", "schedule/", "http://a.example/x"))
            compose.runOnIdle { assertFalse(route, nav.open(route)) }
        shows("today")
    }

    @Test
    fun `the routes are those of the contract`() {
        assertEquals("calendar/month/2027-03", Routes.calendar(CalendarView.Month, LocalDate.of(2027, 3, 31)))
        assertEquals("area/routines/5b0e6c1e", Routes.routine("5b0e6c1e"))
    }
}
