package app.dincharya.e2e

import android.app.KeyguardManager
import android.content.Context
import android.content.res.Configuration
import android.content.res.Resources
import android.os.Bundle
import android.os.PowerManager
import android.os.SystemClock
import android.view.WindowManager
import android.view.inputmethod.InputMethodManager
import androidx.compose.ui.test.ComposeTimeoutException
import androidx.compose.ui.test.SemanticsMatcher
import androidx.compose.ui.test.SemanticsNodeInteraction
import androidx.compose.ui.test.hasClickAction
import androidx.compose.ui.test.hasContentDescription
import androidx.compose.ui.test.hasScrollToIndexAction
import androidx.compose.ui.test.hasScrollToNodeAction
import androidx.compose.ui.test.hasSetTextAction
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.isEnabled
import androidx.compose.ui.test.isHeading
import androidx.compose.ui.test.isSelectable
import androidx.compose.ui.test.junit4.v2.createAndroidComposeRule
import androidx.compose.ui.test.onFirst
import androidx.compose.ui.test.onRoot
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.test.performScrollToIndex
import androidx.compose.ui.test.performScrollToNode
import androidx.compose.ui.test.performTextInput
import androidx.compose.ui.test.performTouchInput
import androidx.compose.ui.test.swipeDown
import androidx.test.platform.app.InstrumentationRegistry
import app.dincharya.MainActivity
import app.dincharya.R
import app.dincharya.data.AppData
import app.dincharya.data.Appearance
import app.dincharya.data.USUAL_ADDRESS
import java.time.Duration
import java.util.Locale
import kotlinx.coroutines.runBlocking
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import org.junit.After
import org.junit.Assert.assertNull
import org.junit.Assume.assumeTrue
import org.junit.Before
import org.junit.Rule
import org.junit.rules.ExternalResource

/**
 * The phone against the disposable backend of tools/l2test/api_backend.py with its invented month. android-tools/e2e.py starts
 * these tests and gives the token and the port or the address as arguments; build.py rehearse runs them without a phone. Nothing of them may stand in a message of a test.
 */
abstract class Journey {
    /** Before the app starts: behind the lock nothing is drawn, and every test would wait in vain. e2e.py knows these words. */
    @get:Rule(order = 0)
    val unlocked = object : ExternalResource() {
        override fun before() {
            if (Rehearsal.on) Rehearsal.begin(app)
            val locked = app.getSystemService(KeyguardManager::class.java).isKeyguardLocked
            check(!locked && app.getSystemService(PowerManager::class.java).isInteractive) { "PHONE IS LOCKED" }
        }
    }

    @get:Rule(order = 1)
    val compose = createAndroidComposeRule<MainActivity>()

    protected val app: Context = InstrumentationRegistry.getInstrumentation().targetContext
    protected val data by lazy { AppData.of(app) }
    private val arguments: Bundle = InstrumentationRegistry.getArguments()
    private fun argument(name: String) = arguments.getString(name) ?: System.getProperty("journey.$name").orEmpty()
    protected val token = argument("token")
    protected val address = argument("address").ifEmpty { "http://127.0.0.1:${argument("port")}" }

    /** The invented owner has English saved; the phone may have another language. */
    protected var texts: Resources = textsOf("en-IN")

    protected fun textsOf(tag: String): Resources =
        app.createConfigurationContext(Configuration(app.resources.configuration).apply { setLocale(Locale.forLanguageTag(tag)) }).resources

    protected fun word(id: Int, vararg values: Any) = texts.getString(id, *values)
    protected fun count(id: Int, number: Int, vararg values: Any) = texts.getQuantityString(id, number, *values)

    /** The connection of the debug app from before the tests waits here, encrypted like the other; RestartTest puts it back. */
    private val before by lazy { Rehearsal.store(app, "before-tests") }
    private val present by lazy { Rehearsal.store(app, "connection") }

    private lateinit var appearance: Appearance
    private var showAmounts = true

    @Before
    fun screenStaysOn() {
        appearance = data.choices.appearance.value
        showAmounts = data.choices.showAmounts.value
        compose.runOnUiThread { compose.activity.window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON) }
    }

    @After
    fun choicesAsBefore() {
        if (!::appearance.isInitialized) return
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

    /** Something outside the phone: `api off`, `confirm Schedule …`, on the same way as the app. See the head of api_backend.py. */
    protected fun backend(command: String): String {
        val request = Request.Builder().url("$address/control").header("Authorization", "Bearer $token").post(command.toRequestBody()).build()
        val answer = control.newCall(request).execute().use { if (it.isSuccessful) it.body.string() else "" }
        check(answer.isNotEmpty() && !answer.startsWith("FAILED")) { "the backend could not do: ${command.substringBefore(' ')}" }
        return answer
    }

    /** The database or Telegram: [texts] stand in the answer, at once or soon. */
    protected fun proves(command: String, vararg texts: String, millis: Long = 10_000): String {
        val end = System.currentTimeMillis() + millis
        while (true) {
            compose.waitForIdle()                                        // in a rehearsal a pressed notification arrives only so
            val answer = backend(command)
            val missing = texts.filter { it !in answer }
            if (missing.isEmpty()) return answer
            check(System.currentTimeMillis() < end) { "$command: $answer\nwithout $missing" }
            Thread.sleep(500)
        }
    }

    /** Seen or read aloud; a row is one sentence for TalkBack. */
    protected fun says(text: String) = hasText(text, substring = true) or hasContentDescription(text, substring = true)

    /** In a rehearsal the clock of Android stands still unless somebody sleeps on it, and what stood on the screen instead is printed. */
    protected fun until(what: String, millis: Long = 20_000, true_: () -> Boolean) = try {
        compose.waitUntil(what, millis) { SystemClock.sleep(20); true_() }
    } catch (late: ComposeTimeoutException) {
        if (Rehearsal.on) println(
            compose.onAllNodes(SemanticsMatcher("any") { true }).fetchSemanticsNodes().reversed().map { node ->          // a dialog comes first
                node.config.toList().filter { (key) -> key.name in SHOWN }.joinToString { (key, value) -> if (key.name == "OnClick") "button" else "$value" }
            }.filter { it.isNotEmpty() }.joinToString("\n", "INSTEAD OF $what\n"),
        )
        throw late
    }

    protected fun there(what: SemanticsMatcher) = compose.onAllNodes(what).fetchSemanticsNodes().isNotEmpty()

    /** Waits, and scrolls a long list to it. */
    protected fun find(what: SemanticsMatcher): SemanticsNodeInteraction {
        until("shown: ${what.description}") {
            there(what) || compose.onAllNodes(hasScrollToNodeAction()).run {
                fetchSemanticsNodes().indices.any { runCatching { get(it).performScrollToNode(what) }.isSuccess }
            }
        }
        return compose.onAllNodes(what).onFirst().also { runCatching { it.performScrollTo() } }
    }

    protected fun see(vararg texts: String) { for (text in texts) find(says(text)).assertExists() }
    protected fun gone(text: String, millis: Long = 20_000) = until("not shown any more: $text", millis) { !there(says(text)) }

    /** A button by its whole word, as soon as it can be pressed. */
    protected fun tap(id: Int) = find((hasText(word(id)) or hasContentDescription(word(id))) and hasClickAction() and isEnabled()).performClick()
    protected fun press(text: String) { find(says(text) and hasClickAction() and isEnabled()).performClick() }

    /** One of a list, a chip or a day of the week by its whole name. */
    protected fun choose(text: String) { find((hasText(text) or hasContentDescription(text)) and hasClickAction() and isEnabled()).performClick() }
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

    protected fun part(name: Int) {
        first(R.string.areas)
        press(word(name))
        title(name)
    }

    protected fun ask(question: String) {
        find(hasSetTextAction()).performTextInput(question)
        tap(R.string.send)
    }

    protected fun refresh() {
        compose.onAllNodes(hasScrollToIndexAction()).run { fetchSemanticsNodes().indices.forEach { runCatching { get(it).performScrollToIndex(0) } } }          // further down the finger only scrolls
        compose.onRoot().performTouchInput { swipeDown(startY = height * 0.35f, endY = height * 0.85f, durationMillis = 400) }
        compose.waitForIdle()
    }

    private companion object {
        val SHOWN = setOf("Text", "ContentDescription", "EditableText", "OnClick", "Selected")
        val control by lazy { OkHttpClient.Builder().readTimeout(Duration.ofSeconds(120)).build() }
    }
}
