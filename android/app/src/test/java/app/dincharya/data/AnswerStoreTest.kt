package app.dincharya.data

import androidx.test.core.app.ApplicationProvider
import java.time.Instant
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
        store().use { it.save("dashboard", "old", day(1)); it.save("dashboard", "योग", day(2)); it.save("bills", "b", day(1)) }
        store().use {
            assertEquals("योग", it.load("dashboard"))
            assertEquals("b", it.load("bills"))
            it.clear()
            assertNull(it.load("dashboard"))
            assertNull(it.newest())
        }
    }

    @Test
    fun `it finds the newest answers and deletes old ones`() = store().use {
        for ((path, n) in listOf("agenda?a" to 1, "agenda?b" to 3, "agenda?c" to 2, "bills" to 4)) it.save(path, "x", day(n))
        assertEquals(listOf("agenda?b", "agenda?c", "agenda?a"), it.paths("agenda?"))
        assertEquals(day(4), it.newest())
        assertEquals(day(1), it.savedAt("agenda?a"))
        it.deleteBefore(day(2))
        assertEquals(listOf("agenda?b", "agenda?c"), it.paths("agenda?"))
    }

    private fun day(n: Int) = Instant.parse("2027-02-0${n}T00:00:00Z")
}
