package app.dincharya

import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.isHeading
import androidx.compose.ui.test.junit4.v2.createAndroidComposeRule
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import org.junit.Assert.assertEquals
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith

/** Example: on the phone, without a backend. */
@RunWith(AndroidJUnit4::class)
class StartTest {
    @get:Rule
    val compose = createAndroidComposeRule<MainActivity>()

    @Test
    fun theDebugAppStarts() {
        val app = InstrumentationRegistry.getInstrumentation().targetContext
        assertEquals("app.dincharya.dev", app.packageName)
        compose.onNode(hasText(app.getString(R.string.today)) and isHeading()).assertExists()
    }
}
