package app.dincharya.ui.areas

import androidx.activity.ComponentActivity
import androidx.compose.material3.Surface
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.unit.Density
import app.dincharya.data.AppData
import app.dincharya.data.Connections
import app.dincharya.data.FakeConnections
import app.dincharya.data.FakePhoneChoices
import app.dincharya.data.FakeRepository
import app.dincharya.data.PhoneChoices
import app.dincharya.data.Repository
import app.dincharya.data.exampleClock
import app.dincharya.ui.Language
import app.dincharya.ui.Navigator
import app.dincharya.ui.Routes
import app.dincharya.ui.theme.DincharyaTheme
import java.time.Clock
import org.junit.Rule
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner

/** What the tests of Areas, its parts and Settings share: one screen on the example answers, and where it leads. */
@RunWith(RobolectricTestRunner::class)
abstract class ScreenTest {
    @get:Rule
    val compose = createAndroidComposeRule<ComponentActivity>()

    protected class Way : Navigator {
        val opened = mutableListOf<String>()
        var backs = 0
        override fun open(route: String) = Routes.isKnown(route).also { if (it) opened += route }
        override fun replace(route: String) { opened += route }
        override fun back() { backs++ }
    }

    protected val way = Way()
    protected var language by mutableStateOf(Language.English)
    private var shown by mutableStateOf<@Composable () -> Unit>({})
    private var number by mutableStateOf(0)
    private var started = false

    /** May be called again with another screen. */
    protected fun show(text: Float = 1f, dark: Boolean = false, content: @Composable () -> Unit) {
        shown = content
        number++
        if (!started) compose.setContent {
            CompositionLocalProvider(LocalDensity provides Density(LocalDensity.current.density, text)) {
                DincharyaTheme(dark, language) { Surface { key(number) { shown() } } }
            }
        }
        started = true
    }

    protected fun data(
        repository: Repository = FakeRepository(), choices: PhoneChoices = FakePhoneChoices(),
        connections: Connections = FakeConnections(), clock: Clock = exampleClock,
    ) = AppData(repository, connections, choices, clock)

    protected fun data(vararg files: String) = data(FakeRepository(*files))

    protected fun says(vararg texts: String) = texts.forEach { compose.onNode(hasText(it)).assertExists() }
    protected fun silent(vararg texts: String) = texts.forEach { compose.onNode(hasText(it, substring = true)).assertDoesNotExist() }

    /** "Name: value" is one item. */
    protected fun fact(name: String, value: String) { compose.onNode(hasText(name) and hasText(value)).assertExists() }
    protected fun press(text: String) { compose.onNodeWithText(text).performScrollTo().performClick() }
}
