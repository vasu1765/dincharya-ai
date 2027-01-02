package app.dincharya.ui.components

import org.junit.Assert.assertEquals
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Test

class MoonTest {
    /** The share of the disc that is lit. */
    private fun lit(tithi: Int) = if (tithi <= 15) (1 - moonEdge(tithi)) / 2 else (1 + moonEdge(tithi)) / 2

    @Test
    fun `it grows to Purnima and shrinks to Amavasya`() {
        for (n in 1..14) assertTrue("$n", lit(n) < lit(n + 1))
        for (n in 16..29) assertTrue("$n", lit(n) > lit(n + 1))
        assertTrue(lit(15) > 0.99 && lit(30) < 0.01)
        assertEquals(0.5f, lit(8), 0.001f)
    }

    @Test
    fun `Krishna Ekadashi is the crescent of the design`() = assertEquals(-0.588f, moonEdge(26), 0.001f)

    @Test
    fun `there is no moon without a Tithi`() {
        assertThrows(IllegalArgumentException::class.java) { moonEdge(0) }
        assertThrows(IllegalArgumentException::class.java) { moonEdge(31) }
    }
}
