package app.dincharya.ui.routines

import androidx.compose.ui.test.assertCountEquals
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.onNodeWithText
import app.dincharya.data.FakeRepository
import app.dincharya.data.Problem
import app.dincharya.data.exampleClock
import app.dincharya.ui.Routes
import app.dincharya.ui.areas.ScreenTest
import java.time.Clock
import java.time.Duration
import org.junit.Assert.assertEquals
import org.junit.Test

private const val YOGA = "5b0e6c1e-0000-4000-8000-000000000021"

class RoutinesTest : ScreenTest() {
    @Test
    fun `this week in days, last week in a line, no judgement`() {
        show { RoutinesScreen(data(), way) }
        says("This week · Mon 8 to Sun 14 Feb", "Last week · 1 to 7 Feb", "Not marked: Mon", "30 min reported", "Unroll the mat")
        fact("Yoga", "6 of 5 days · 1 h 5 min")
        fact("Walk", "3 of 3 days · 1 h 25 min")
        compose.onAllNodes(hasText("Monday, marked")).assertCountEquals(1)
        compose.onAllNodes(hasText("Monday, not marked")).assertCountEquals(1)
        silent("%", "missed", "streak")
        compose.onNode(hasText("Yoga") and hasText("of 5 days")).assertExists()
        press("of 5 days")
        assertEquals(listOf(Routes.routine(YOGA)), way.opened)
    }

    @Test
    fun `empty and off say what to send`() {
        show { RoutinesScreen(data("routines.empty"), way) }
        says("No routines yet.", "Track yoga, 5 times a week")
        show { RoutinesScreen(data("routines.off"), way) }
        says("Routines are off", "/settings arogya on", "Earlier marks are kept.")
    }

    @Test
    fun `one routine shows both weeks and how to mark a day`() {
        show { RoutineScreen(data(), way, YOGA) }
        says("This week · Mon 8 to Sun 14 Feb", "Last week · 1 to 7 Feb", "Lie still for five minutes", "Did Yoga 40 minutes")
        compose.onAllNodes(hasText("Your steps")).assertCountEquals(1)
        show { RoutineScreen(data(FakeRepository(problem = Problem.NotFound)), way, "x") }
        press("All routines")
        assertEquals(1, way.backs)
    }

    @Test
    fun `a saved week of the past keeps its name, and days after it are not called not marked`() {
        val later = Clock.offset(exampleClock, Duration.ofDays(7))
        show { RoutinesScreen(data(FakeRepository(saved = true, problem = Problem.NotReachable), clock = later), way) }
        says("Last week · 8 to 14 Feb", "1 to 7 Feb", "Offline · as of Tue, 9 Feb, 7:05 AM", "Not marked: Mon")
        compose.onNodeWithText("This week", substring = true).assertDoesNotExist()
    }
}
