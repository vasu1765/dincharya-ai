package app.dincharya.ui

import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.semantics.SemanticsActions
import androidx.compose.ui.test.SemanticsMatcher
import androidx.compose.ui.test.hasClickAction
import androidx.compose.ui.test.junit4.ComposeContentTestRule
import androidx.compose.ui.text.TextLayoutResult
import androidx.compose.ui.unit.Density
import app.dincharya.data.AppData
import app.dincharya.data.FakeConnections
import app.dincharya.data.FakePhoneChoices
import app.dincharya.data.Repository
import app.dincharya.data.exampleClock
import app.dincharya.ui.theme.DincharyaTheme
import java.time.Clock
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue

/** Where a screen wanted to go. */
class Recorder : Navigator {
    val opened = mutableListOf<String>()
    val replaced = mutableListOf<String>()
    var backs = 0
    override fun open(route: String): Boolean { assertTrue(route, Routes.isKnown(route)); opened += route; return true }
    override fun replace(route: String) { replaced += route }
    override fun back() { backs++ }
}

fun dataOf(repository: Repository, clock: Clock = exampleClock, connections: FakeConnections = FakeConnections(), showAmounts: Boolean = true) =
    AppData(repository, connections, FakePhoneChoices(showAmounts = showAmounts), clock)

fun ComposeContentTestRule.show(language: Language = Language.English, text: Float = 1f, content: @Composable () -> Unit) = setContent {
    CompositionLocalProvider(LocalDensity provides Density(LocalDensity.current.density, text)) { DincharyaTheme(false, language) { content() } }
}

/** No text that is on the screen is cut, and every control has 48 dp. */
fun ComposeContentTestRule.assertReadable() {
    val texts = onAllNodes(SemanticsMatcher.keyIsDefined(SemanticsActions.GetTextLayoutResult), useUnmergedTree = true).fetchSemanticsNodes()
    assertTrue(texts.isNotEmpty())
    for (node in texts) {
        val result = mutableListOf<TextLayoutResult>()
        node.config[SemanticsActions.GetTextLayoutResult].action!!(result)
        // as in ComponentsTest: hasVisualOverflow also counts empty room to the right of a short line
        val text = result[0]
        val cut = text.multiParagraph.didExceedMaxLines || text.multiParagraph.height > text.size.height + 1 ||
            (0 until text.lineCount).any { text.isLineEllipsized(it) || text.getLineRight(it) > text.size.width + 1 }
        assertFalse("${text.layoutInput.text} is cut", cut)
    }
    for (node in onAllNodes(hasClickAction()).fetchSemanticsNodes()) assertTrue("${node.config} is too low", node.size.height / density.density >= 47.9f)
}
