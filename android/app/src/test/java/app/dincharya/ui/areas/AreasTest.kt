package app.dincharya.ui.areas

import androidx.compose.runtime.Composable
import androidx.compose.ui.semantics.SemanticsActions
import androidx.compose.ui.semantics.SemanticsProperties
import androidx.compose.ui.semantics.getOrNull
import androidx.compose.ui.test.SemanticsMatcher
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.hasClickAction
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.text.TextLayoutResult
import app.dincharya.data.AppData
import app.dincharya.data.FakeConnections
import app.dincharya.data.FakePhoneChoices
import app.dincharya.data.FakeRepository
import app.dincharya.data.Problem
import app.dincharya.ui.Language
import app.dincharya.ui.Routes
import app.dincharya.ui.bills.BillsScreen
import app.dincharya.ui.learning.GoalScreen
import app.dincharya.ui.learning.LearningScreen
import app.dincharya.ui.reflection.ReflectionScreen
import app.dincharya.ui.routines.RoutineScreen
import app.dincharya.ui.routines.RoutinesScreen
import app.dincharya.ui.settings.ConnectionScreen
import app.dincharya.ui.settings.SettingsScreen
import app.dincharya.ui.settings.StatusScreen
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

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

    @Test
    fun `each part has its line and opens`() {
        show { AreasScreen(data(), way) }
        fact("Learning", "2 topics due for revision")
        fact("Routines", "This week: Yoga 1 of 5 · Walk 0 of 3")
        fact("Bills", "Electricity open since 5 Feb")
        fact("Reflection", "Question at 9:30 PM")
        for (name in listOf("Learning", "Routines", "Bills", "Reflection")) press(name)
        assertEquals(listOf(Routes.LEARNING, Routes.ROUTINES, Routes.BILLS, Routes.REFLECTION), way.opened)
    }

    @Test
    fun `a part that is off stays in the list`() {
        show { AreasScreen(data("dashboard.parts-off"), way) }
        for (name in listOf("Learning", "Routines", "Bills", "Reflection")) fact(name, "Off")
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
    fun `with 200 percent nothing is cut, and every control is 48 high`() {
        val trouble = data(FakeRepository("health.trouble"), FakePhoneChoices(showAmounts = false), FakeConnections())
        show(text = 2f) {}
        for (each in Language.entries) for ((name, screen) in screens + settings) for (data in listOf(data(), trouble)) {
            language = each
            show { screen(data) }
            val texts = compose.onAllNodes(SemanticsMatcher.keyIsDefined(SemanticsActions.GetTextLayoutResult), useUnmergedTree = true).fetchSemanticsNodes()
            assertTrue(name, texts.isNotEmpty())
            for (node in texts) {
                val result = mutableListOf<TextLayoutResult>()
                node.config[SemanticsActions.GetTextLayoutResult].action!!(result)
                // not hasVisualOverflow: it also compares the free room around a short line that was measured again
                with(result[0]) {
                    val width = (0 until lineCount).maxOf { getLineRight(it) - getLineLeft(it) }
                    val cut = width > size.width + 1 || multiParagraph.height > size.height + 1 || (0 until lineCount).any(::isLineEllipsized)
                    assertFalse("$each, $name: ${layoutInput.text} is cut: $width x ${multiParagraph.height} in $size", cut)
                }
            }
            for (node in compose.onAllNodes(hasClickAction()).fetchSemanticsNodes()) {
                val height = node.size.height / compose.density.density
                assertTrue("$name: ${node.config.getOrNull(SemanticsProperties.Text)} is $height high", height >= 47.9f)
            }
        }
    }
}
