package app.dincharya.e2e

import android.app.KeyguardManager
import android.content.Context
import android.content.res.Configuration
import android.content.res.Resources
import android.os.Bundle
import android.os.PowerManager
import android.view.WindowManager
import android.view.inputmethod.InputMethodManager
import androidx.compose.ui.test.SemanticsMatcher
import androidx.compose.ui.test.SemanticsNodeInteraction
import androidx.compose.ui.test.hasClickAction
import androidx.compose.ui.test.hasContentDescription
import androidx.compose.ui.test.hasScrollToNodeAction
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.isHeading
import androidx.compose.ui.test.isSelectable
import androidx.compose.ui.test.junit4.v2.createAndroidComposeRule
import androidx.compose.ui.test.onFirst
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.test.performScrollToNode
import androidx.test.platform.app.InstrumentationRegistry
import app.dincharya.MainActivity
import app.dincharya.R
import app.dincharya.data.AppData
import app.dincharya.data.ConnectionStore
import app.dincharya.data.USUAL_ADDRESS
import java.net.Socket
import java.util.Locale
import kotlinx.coroutines.runBlocking
import org.junit.After
import org.junit.Assert.assertNull
import org.junit.Assume.assumeTrue
import org.junit.Before
import org.junit.Rule
import org.junit.rules.ExternalResource

/**
 * The phone against the disposable backend of tools/l2test/api_backend.py with its invented month. android-tools/e2e.py starts
 * these tests and gives port, token and control as arguments. Nothing of them may stand in a message of a test.
 */
abstract class Journey {
    /** Before the app starts: behind the lock nothing is drawn, and every test would wait in vain. e2e.py knows these words. */
    @get:Rule(order = 0)
    val unlocked = object : ExternalResource() {
        override fun before() {
            val locked = app.getSystemService(KeyguardManager::class.java).isKeyguardLocked
            check(!locked && app.getSystemService(PowerManager::class.java).isInteractive) { "PHONE IS LOCKED" }
        }
    }

    @get:Rule(order = 1)
    val compose = createAndroidComposeRule<MainActivity>()

    protected val app: Context = InstrumentationRegistry.getInstrumentation().targetContext
    protected val data = AppData.of(app)
    private val arguments: Bundle = InstrumentationRegistry.getArguments()
    protected val token = arguments.getString("token").orEmpty()
    protected val address = "http://127.0.0.1:${arguments.getString("port")}"

    /** The invented owner has English saved; the phone may have another language. */
    protected var texts: Resources = textsOf("en-IN")

    protected fun textsOf(tag: String): Resources =
        app.createConfigurationContext(Configuration(app.resources.configuration).apply { setLocale(Locale.forLanguageTag(tag)) }).resources

    protected fun word(id: Int, vararg values: Any) = texts.getString(id, *values)
    protected fun count(id: Int, number: Int, vararg values: Any) = texts.getQuantityString(id, number, *values)

    /** The connection of the debug app from before the tests waits here, encrypted like the other; RestartTest puts it back. */
    private val before = ConnectionStore(app, "before-tests")
    private val present = ConnectionStore(app)

    private val appearance = data.choices.appearance.value
    private val showAmounts = data.choices.showAmounts.value

    @Before
    fun screenStaysOn() = compose.runOnUiThread { compose.activity.window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON) }

    @After
    fun choicesAsBefore() {
        data.choices.setAppearance(appearance)
        data.choices.setShowAmounts(showAmounts)
    }

    protected fun connected() {
        assumeTrue("only with e2e.py --backend", token.isNotEmpty())
        present.token()?.let { if (present.address() != address) before.save(present.address(), it) }
        runBlocking { assertNull(data.connections.connect(address, token)) }
    }

    /** Deletes the test token and the answers, and gives the app back its earlier connection. */
    protected fun disconnect() = runBlocking {
        data.connections.forgetToken()
        before.token()?.let { data.connections.connect(before.address(), it) }
            ?: data.connections.connect(USUAL_ADDRESS, "none").also { data.connections.forgetToken() }
        app.deleteSharedPreferences("before-tests")
    }

    /** Something outside the phone: `api off`, `confirm Schedule …`. See the head of api_backend.py. */
    protected fun backend(command: String): String =
        Socket("127.0.0.1", checkNotNull(arguments.getString("control")).toInt()).use { line ->
            line.soTimeout = 120_000
            line.getOutputStream().write("$token $command\n".toByteArray())
            line.getInputStream().bufferedReader().readLine().orEmpty()
        }.also { check(it.isNotEmpty() && !it.startsWith("FAILED")) { "the backend could not do: ${command.substringBefore(' ')}" } }

    /** Seen or read aloud; a row is one sentence for TalkBack. */
    protected fun says(text: String) = hasText(text, substring = true) or hasContentDescription(text, substring = true)

    protected fun there(what: SemanticsMatcher) = compose.onAllNodes(what).fetchSemanticsNodes().isNotEmpty()

    /** Waits, and scrolls a long list to it. */
    protected fun find(what: SemanticsMatcher): SemanticsNodeInteraction {
        compose.waitUntil("shown: ${what.description}", 20_000) {
            there(what) || compose.onAllNodes(hasScrollToNodeAction()).run {
                fetchSemanticsNodes().indices.any { runCatching { get(it).performScrollToNode(what) }.isSuccess }
            }
        }
        return compose.onAllNodes(what).onFirst().also { runCatching { it.performScrollTo() } }
    }

    protected fun see(vararg texts: String) { for (text in texts) find(says(text)).assertExists() }
    protected fun gone(text: String, millis: Long = 20_000) = compose.waitUntil("not shown any more: $text", millis) { !there(says(text)) }

    /** A button by its whole word. */
    protected fun tap(id: Int) = find((hasText(word(id)) or hasContentDescription(word(id))) and hasClickAction()).performClick()
    protected fun press(text: String) { find(says(text) and hasClickAction()).performClick() }
    protected fun place(label: Int) {
        closeKeyboard()                                                  // the bar hides while it is open
        find((hasText(word(label)) or hasContentDescription(word(label))) and isSelectable()).performClick()
    }

    protected fun closeKeyboard() = compose.runOnUiThread {
        val window = compose.activity.window.decorView
        compose.activity.getSystemService(InputMethodManager::class.java).hideSoftInputFromWindow(window.windowToken, 0)
    }
    protected fun title(id: Int) { find(hasText(word(id)) and isHeading()) }
    protected fun back() { find(hasContentDescription(word(R.string.back))).performClick() }

    /** Goes to the first screen of an entry of the bar, wherever it was left. */
    protected fun first(label: Int) { place(label); place(label) }
}
