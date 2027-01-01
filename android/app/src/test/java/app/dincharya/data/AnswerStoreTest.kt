package app.dincharya.data

import androidx.test.core.app.ApplicationProvider
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner

/** Example: Android classes on the laptop, here the real SQLite. */
@RunWith(RobolectricTestRunner::class)
class AnswerStoreTest {
    private fun store() = AnswerStore(ApplicationProvider.getApplicationContext())

    @Test
    fun `the last answer of a path stays after a restart until it is replaced or deleted`() {
        store().use { it.save("dashboard", "old"); it.save("dashboard", "योग"); it.save("bills", "b") }
        store().use {
            assertEquals("योग", it.load("dashboard"))
            assertEquals("b", it.load("bills"))
            it.clear()
            assertNull(it.load("dashboard"))
        }
    }
}
