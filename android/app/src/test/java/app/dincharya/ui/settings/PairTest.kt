package app.dincharya.ui.settings

import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.junit4.v2.createComposeRule
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import app.dincharya.data.FakeConnections
import app.dincharya.data.Pairing
import app.dincharya.data.Problem
import app.dincharya.ui.Language
import app.dincharya.ui.assertReadable
import app.dincharya.ui.show
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner

@RunWith(RobolectricTestRunner::class)
class PairTest {
    @get:Rule
    val compose = createComposeRule()

    private val pairing = Pairing("https://laptop.example", "invented-token-0123456789")
    private var connected = 0

    private fun open(connections: FakeConnections, what: Pairing? = pairing, language: Language = Language.English, text: Float = 1f) =
        compose.show(language, text) { PairScreen(connections, what, onNo = {}) { connected++ } }

    @Test
    fun `it asks first, and then connects`() {
        val connections = FakeConnections(hasToken = false)
        open(connections)
        compose.onNodeWithText("https://laptop.example").assertIsDisplayed()
        compose.runOnIdle { assertEquals(false, connections.state.value!!.hasToken) }
        compose.onNodeWithText("Connect").performClick()
        compose.runOnIdle { assertEquals("https://laptop.example" to true, connections.state.value!!.run { address to hasToken }); assertEquals(1, connected) }
    }

    @Test
    fun `without an answer the former connection stays`() {
        val connections = FakeConnections(problem = Problem.NotReachable)
        val before = connections.state.value
        open(connections)
        compose.onNodeWithText("Connect").performClick()
        compose.onNodeWithText("No answer from the laptop.", substring = true).assertIsDisplayed()
        compose.runOnIdle { assertEquals(before, connections.state.value); assertEquals(0, connected) }
    }

    @Test
    fun `another link connects nothing`() {
        open(FakeConnections(), what = null)
        compose.onNodeWithText("Connect").assertDoesNotExist()
        assertTrue(connected == 0)
    }

    @Test
    fun `large Hindi text is not cut`() {
        open(FakeConnections(), language = Language.Hindi, text = 2f)
        compose.assertReadable()
    }
}
