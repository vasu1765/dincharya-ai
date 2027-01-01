package app.dincharya.ui

import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.assertIsSelected
import androidx.compose.ui.test.hasClickAction
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.isHeading
import androidx.compose.ui.test.junit4.v2.createComposeRule
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import app.dincharya.ui.theme.DincharyaTheme
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner

/** Example: click and check a Compose screen without a phone. */
@RunWith(RobolectricTestRunner::class)
class NavigationTest {
    @get:Rule
    val compose = createComposeRule()

    @Test
    fun `all five places open`() {
        compose.setContent { DincharyaTheme { App() } }
        for (name in listOf("Calendar", "Assistant", "Areas", "Settings", "Today")) {
            compose.onNode(hasText(name) and hasClickAction()).performClick().assertIsSelected()
            compose.onNode(hasText(name) and isHeading()).assertIsDisplayed()
        }
    }
}
