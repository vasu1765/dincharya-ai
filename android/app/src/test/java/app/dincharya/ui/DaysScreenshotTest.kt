package app.dincharya.ui

import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.test.hasClickAction
import androidx.compose.ui.test.hasContentDescription
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.onRoot
import androidx.compose.ui.test.performClick
import androidx.compose.ui.unit.Density
import app.dincharya.DincharyaApp
import app.dincharya.data.Appearance
import app.dincharya.data.Language
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

/** The whole app with the data of screens.html. The numbers are those of DESIGN section 10; the others are further views. */
@RunWith(RobolectricTestRunner::class)
class DaysScreenshotTest {
    @get:Rule
    val compose = createComposeRule()

    private fun start(march: March = March(), dark: Boolean = false, text: Float = 1f) = compose.setContent {
        CompositionLocalProvider(LocalDensity provides Density(LocalDensity.current.density, text)) {
            DincharyaApp(march.app(if (dark) Appearance.Dark else Appearance.Light))
        }
    }
    private fun press(text: String) =
        compose.onNode((hasText(text, substring = true) or hasContentDescription(text)) and hasClickAction()).performClick()
    private fun picture(name: String) = compose.onRoot().assertPicture("days-$name")

    @Test fun today1() { start(); picture("1-today") }
    @Test fun month2() { start(dark = true); press("Calendar"); picture("2-month") }
    @Test fun day3() { start(March(language = Language.Hi)); press("कैलेंडर"); press("गुरुवार 4 मार्च"); picture("3-day-hindi") }
    @Test fun today5() { start(March(offline = true, billsOff = true, language = Language.Hinglish), dark = true); picture("5-today-offline") }
    @Test fun assistant6() { start(); press("Assistant"); picture("6-assistant") }

    @Test @Config(qualifiers = "+h1300dp") fun todayLarge() { start(text = 2f); picture("today-200") }
    @Test @Config(qualifiers = "+w320dp-h1400dp") fun monthLarge() { start(text = 2f); press("Calendar"); picture("month-200-narrow") }
    @Test @Config(qualifiers = "+h1100dp") fun monthLight() { start(); press("Calendar"); picture("month-long") }
    @Test fun week() { start(); press("Calendar"); press("Week"); picture("week") }
    @Test fun schedules() { start(); press("Calendar"); press("All schedules"); picture("schedules") }
    @Test fun schedule() { start(); press("6:10 PM, Walk"); picture("schedule") }
    @Test fun assistantOffline() { start(March(offline = true), dark = true); press("Assistant"); picture("assistant-offline") }
}
