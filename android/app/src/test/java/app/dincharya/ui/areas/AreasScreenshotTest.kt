package app.dincharya.ui.areas

import androidx.compose.runtime.Composable
import androidx.compose.ui.test.hasContentDescription
import androidx.compose.ui.test.onRoot
import androidx.compose.ui.test.performClick
import app.dincharya.data.AppData
import app.dincharya.data.FakeConnections
import app.dincharya.data.FakePhoneChoices
import app.dincharya.data.FakeRepository
import app.dincharya.ui.Language
import app.dincharya.ui.assertPicture
import app.dincharya.ui.bills.BillsScreen
import app.dincharya.ui.learning.GoalScreen
import app.dincharya.ui.learning.LearningScreen
import app.dincharya.ui.reflection.ReflectionScreen
import app.dincharya.ui.routines.RoutinesScreen
import app.dincharya.ui.settings.ConnectionScreen
import app.dincharya.ui.settings.SettingsScreen
import app.dincharya.ui.settings.StatusScreen
import org.junit.Test
import org.robolectric.annotation.Config

/** The screens of this package with the invented data of screens.html. `routines-200` is reference state 4 of DESIGN section 10. */
class AreasScreenshotTest : ScreenTest() {
    private val march = AppData(March, FakeConnections().apply { lastSaved.value = March.now }, FakePhoneChoices(), March.clock)

    private fun picture(name: String, dark: Boolean = false, said: Language = Language.English, text: Float = 1f, content: @Composable () -> Unit) {
        language = said
        show(text, dark, content)
        compose.onRoot().assertPicture(name)
    }

    @Test fun areas() = picture("areas-light") { AreasScreen(march, way) }
    @Test @Config(qualifiers = "+h1040dp") fun learning() = picture("learning-light") { LearningScreen(march, way) }
    @Test @Config(qualifiers = "+h1420dp") fun goal() = picture("goal-hinglish-dark", true, Language.Hinglish) { GoalScreen(march, way, "1") }
    @Test @Config(qualifiers = "+h2400dp") fun goalLarge() = picture("goal-200", text = 2f) { GoalScreen(data(), way, "1") }
    @Test @Config(qualifiers = "+h1500dp") fun routinesLarge() = picture("routines-200", text = 2f) { RoutinesScreen(march, way) }
    @Test @Config(qualifiers = "+h960dp") fun routinesHindi() = picture("routines-hindi-dark", true, Language.Hindi) { RoutinesScreen(march, way) }
    @Test fun bills() = picture("bills-light") { BillsScreen(march, way) }
    @Test fun billsOff() = picture("bills-off-light") { BillsScreen(data("bills.off"), way) }
    @Test fun reflection() = picture("reflection-dark", true) { ReflectionScreen(march, way) }
    @Test @Config(qualifiers = "+h1420dp") fun settings() = picture("settings-screen-light") { SettingsScreen(march, way) }
    @Test fun connection() = picture("connection-light") { ConnectionScreen(march, way) }
    @Test @Config(qualifiers = "+h1300dp") fun statusTrouble() =
        picture("status-trouble-hindi-dark", true, Language.Hindi) { StatusScreen(data(FakeRepository("health.trouble")), way) }

    @Test
    fun billsHidden() {
        show(dark = true) { BillsScreen(AppData(March, FakeConnections(), FakePhoneChoices(showAmounts = false), March.clock), way) }
        compose.onAllNodes(hasContentDescription("Amount hidden"))[1].performClick()
        compose.onRoot().assertPicture("bills-hidden-dark")
    }
}
