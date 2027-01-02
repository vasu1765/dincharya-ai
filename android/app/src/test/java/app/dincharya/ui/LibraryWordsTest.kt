package app.dincharya.ui

import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.hasClickAction
import app.dincharya.ui.change.TimeDialog
import java.time.LocalTime
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner

/** The dialogs of Material bring their own words, also those of a pseudo language. */
@RunWith(RobolectricTestRunner::class)
class LibraryWordsTest {
    @get:Rule
    val compose = createComposeRule()

    @Test
    fun `morning and afternoon have no invisible signs`() {
        compose.show { TimeDialog(LocalTime.of(9, 0), {}, {}) }
        val words = compose.onAllNodes(hasClickAction()).fetchSemanticsNodes().flatMap { node -> node.config.toList().map { (_, value) -> value.toString() } }
        assertTrue("$words", words.any { it.replace(".", "").equals("[pm]", true) })
        assertFalse(words.any { text -> text.any { it == '\u200e' || it == '\u200f' } })
    }
}
