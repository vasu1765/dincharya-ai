package app.dincharya.ui.bills

import androidx.compose.ui.semantics.SemanticsProperties
import androidx.compose.ui.semantics.getOrNull
import androidx.compose.ui.test.SemanticsMatcher
import androidx.compose.ui.test.hasContentDescription
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import app.dincharya.data.FakePhoneChoices
import app.dincharya.data.FakeRepository
import app.dincharya.data.Loaded
import app.dincharya.data.Problem
import app.dincharya.data.Repository
import app.dincharya.ui.areas.ScreenTest
import kotlinx.coroutines.flow.flowOf
import org.junit.Assert.assertEquals
import org.junit.Test

class BillsTest : ScreenTest() {
    /** Everything TalkBack or a test could read, also inside merged items. */
    private fun everything() = compose.onAllNodes(SemanticsMatcher("any") { true }, useUnmergedTree = true).fetchSemanticsNodes().joinToString("\n") {
        "${it.config.getOrNull(SemanticsProperties.Text)} ${it.config.getOrNull(SemanticsProperties.ContentDescription)}"
    }

    private fun year(step: String) = compose.onNodeWithContentDescription(step).performScrollTo().performClick()

    @Test
    fun `open, coming and paid, with amounts`() {
        show { BillsScreen(data(), way) }
        says("Electricity, 5 February, was due 4 days ago", "Rent, 12 February, due in 3 days", "Paid in 2027", "₹1,240.50", "₹18,000")
        says("The year is the year of payment. Done on a reminder does not mean paid.")
        silent("19,240")                                                 // no overall sum
    }

    @Test
    fun `hidden amounts are nowhere, and a tap shows one until the screen or the year is left`() {
        show { BillsScreen(data(FakeRepository(), FakePhoneChoices(showAmounts = false)), way) }
        fun amounts() = Regex("₹[0-9,.]+").findAll(everything()).map { it.value }.distinct().toList()
        assertEquals(emptyList<String>(), amounts())
        compose.onAllNodes(hasContentDescription("Amount hidden"))[2].performScrollTo().performClick()
        assertEquals(listOf("₹18,000"), amounts())
        year("Year before")
        says("Paid in 2026")
        assertEquals(emptyList<String>(), amounts())
        year("Year after")
        assertEquals(emptyList<String>(), amounts())
    }

    @Test
    fun `another year changes only what was paid`() {
        show { BillsScreen(data(), way) }
        compose.onNodeWithContentDescription("Year after").assertDoesNotExist()
        year("Year before")
        says("Paid in 2026", "₹1,24,000", "Electricity, 5 February, was due 4 days ago")
        year("Year after")
        says("Paid in 2027", "₹18,000")
    }

    @Test
    fun `a year that is not saved does not hide the rest`() {
        val fake = FakeRepository()
        val old = object : Repository by fake {
            override fun bills(year: Int?) = if (year == null) fake.bills(null) else flowOf(Loaded(problem = Problem.NotReachable))
        }
        show { BillsScreen(data(old), way) }
        year("Year before")
        says("Paid in 2026", "Not read yet. This needs the connection to the laptop.", "Rent, 12 February, due in 3 days")
    }

    @Test
    fun `offline says as of, never that a bill is open or paid now`() {
        show { BillsScreen(data(FakeRepository(saved = true, problem = Problem.NotReachable)), way) }
        says("Open · as of 7:05 AM", "Paid in 2027 · as of 7:05 AM")
        show { BillsScreen(data(FakeRepository("bills.empty", saved = true, problem = Problem.NotReachable)), way) }
        says("No payment is recorded in 2027.", "Paid in 2027 · as of 7:05 AM")
    }

    @Test
    fun `empty and off say what to send`() {
        show { BillsScreen(data("bills.empty"), way) }
        says("No bills yet.", "Track the electricity bill", "No payment is recorded in 2027.")
        show { BillsScreen(data("bills.off"), way) }
        says("Bills are off", "/settings vittiya on", "Earlier payments are kept.")
        silent("Paid in")
    }
}
