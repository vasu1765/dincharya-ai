package app.dincharya.ui.components

import android.content.ClipboardManager
import android.content.Context
import androidx.activity.ComponentActivity
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.width
import androidx.compose.material3.LocalContentColor
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.semantics.SemanticsActions
import androidx.compose.ui.semantics.SemanticsProperties
import androidx.compose.ui.test.SemanticsMatcher
import androidx.compose.ui.test.assertCountEquals
import androidx.compose.ui.test.assertHeightIsAtLeast
import androidx.compose.ui.test.assertIsNotEnabled
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.assertIsSelected
import androidx.compose.ui.test.assertTextEquals
import androidx.compose.ui.test.assertWidthIsAtLeast
import androidx.compose.ui.test.hasClickAction
import androidx.compose.ui.test.hasContentDescription
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.isHeading
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performTextInput
import androidx.compose.ui.text.TextLayoutResult
import androidx.compose.ui.unit.Density
import androidx.compose.ui.unit.dp
import androidx.test.core.app.ApplicationProvider
import app.dincharya.data.Appearance
import app.dincharya.data.StoredPhoneChoices
import app.dincharya.ui.App
import app.dincharya.ui.Language
import app.dincharya.ui.Place
import app.dincharya.ui.Screens
import app.dincharya.ui.settings.PhoneSettingsRows
import app.dincharya.ui.theme.DincharyaTheme
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

/** What TalkBack hears, touch targets, 200 % text, and what the components do. DESIGN sections 3, 4 and 7. */
@RunWith(RobolectricTestRunner::class)
class ComponentsTest {
    @get:Rule
    val compose = createAndroidComposeRule<ComponentActivity>()

    private fun show(language: Language = Language.English, text: Float = 1f, content: @Composable () -> Unit) = compose.setContent {
        CompositionLocalProvider(LocalDensity provides Density(LocalDensity.current.density, text)) {
            DincharyaTheme(false, language) { content() }
        }
    }
    private fun says(text: String) = compose.onNodeWithText(text).assertExists()

    @Test
    fun `an entry is one sentence, and the day is read in the order of the clock`() {
        show { Samples.Today() }
        says("5:30 PM to 6:10 PM, Walk")
        says("7:00 PM to 7:45 PM, Study: Statistics, next topic Sampling")
        says("1:00 PM, Call the plumber")
        val top = { text: String -> compose.onNodeWithText(text).fetchSemanticsNode().positionInRoot.y }
        val order = listOf("2 earlier today", "Now 12:10 PM", "1:00 PM, Call the plumber", "5:30 PM to 6:10 PM, Walk", "Sunset 6:23 PM").map(top)
        assertEquals(order.sorted(), order)
    }

    @Test
    fun `a day of the month says weekday, date, Tithi and appointments`() {
        var opened = ""
        show { Samples.Month { opened = it.toString() } }
        says("Monday 1 March, Krishna Navami, 1 appointment")
        says("Saturday 6 March, Krishna Trayodashi, 1 appointment, Maha Shivaratri")
        says("Friday 5 March, Krishna Dwadashi, no appointments")
        says("Tuesday 30 March, Krishna Saptami")                        // the appointments were not read yet
        says("Wednesday 31 March, 1 appointment")                        // an uncertain Tithi is not named
        compose.onNodeWithText("Thursday 4 March, today, Krishna Ekadashi, 4 appointments").assertHeightIsAtLeast(48.dp).performClick()
        assertEquals("2027-03-04", opened)
    }

    @Test
    fun `marks are words, and the connection says where it leads`() {
        show { Column { Samples.Routines() } }
        says("Wednesday, not marked")
        compose.onAllNodes(hasText("Monday, marked")).assertCountEquals(2)
        says("Not marked: Wed · 1 h 10 min reported")
        compose.onNode(hasText("Yoga") and isHeading()).assertExists()
    }

    @Test
    fun `the cloud says state, time and target`() {
        show { Column { ConnectionButton(Cloud.Connected, Samples.now, Samples.today, {}); ConnectionButton(Cloud.Offline, Samples.today.minusDays(1).atTime(8, 10), Samples.today, {}) } }
        compose.onNodeWithContentDescription("Connected, as of 12:10 PM. Opens connection").assertHeightIsAtLeast(48.dp)
        compose.onNodeWithContentDescription("Offline, as of Wed, 3 Mar, 8:10 AM. Opens connection").assertExists()
    }

    @Test
    fun `every control is at least 48 high`() {
        val content = mutableStateOf<@Composable () -> Unit>({})
        show { content.value() }
        for (sample in listOf<@Composable () -> Unit>(
            { App(Screens(today = { Samples.Today() })) }, { Samples.Day() }, { Samples.Month() }, { Samples.Routines() },
            { Samples.LearningAndBills() }, { Samples.Assistant() }, { Samples.AssistantOffline() }, { Samples.States() },
        )) {
            content.value = sample
            val controls = compose.onAllNodes(hasClickAction()).fetchSemanticsNodes()
            assertTrue(controls.isNotEmpty())
            for (node in controls) {
                val name = node.config.getOrElseNullable(SemanticsProperties.Text) { null } ?: node.config.getOrElseNullable(SemanticsProperties.ContentDescription) { null }
                val height = node.size.height / compose.density.density
                assertTrue("$name is $height high", height >= 47.9f)
            }
        }
    }

    @Test
    @Config(qualifiers = "w412dp-h900dp")
    fun `no text is cut on three widths, in three sizes and three languages`() {
        val content = mutableStateOf<@Composable () -> Unit>({})
        var language by mutableStateOf(Language.English)
        var scale by mutableStateOf(1f)
        var width by mutableStateOf(320)
        compose.setContent {
            CompositionLocalProvider(LocalDensity provides Density(LocalDensity.current.density, scale)) {
                DincharyaTheme(false, language) { Box(Modifier.width(width.dp)) { content.value() } }
            }
        }
        val wrong = mutableSetOf<String>()
        for (w in listOf(320, 360, 412)) for (size in listOf(1f, 1.3f, 2f)) for (each in Language.entries) for (sample in listOf<@Composable () -> Unit>(
            { App(Screens(today = { Samples.Today() })) }, { Samples.Day() }, { Samples.Month() }, { Samples.Routines() },
            { Samples.LearningAndBills() }, { Samples.Assistant() }, { Samples.States() }, { Samples.Next() },
            { MainBar(Place.Today, {}) }, { MainBar(Place.Calendar, {}) }, { MainBar(Place.Assistant, {}) }, { MainBar(Place.Areas, {}) }, { MainBar(Place.Settings, {}) },
        )) {
            width = w; scale = size; language = each
            content.value = sample
            val texts = compose.onAllNodes(SemanticsMatcher.keyIsDefined(SemanticsActions.GetTextLayoutResult), useUnmergedTree = true).fetchSemanticsNodes()
            assertTrue(texts.isNotEmpty())
            for (node in texts) {
                val result = mutableListOf<TextLayoutResult>()
                node.config[SemanticsActions.GetTextLayoutResult].action!!(result)
                val text = result[0]
                val words = text.layoutInput.text.text
                // not hasVisualOverflow: it also counts empty room to the right of a short line
                val cut = text.multiParagraph.didExceedMaxLines || text.multiParagraph.height > text.size.height + 1 ||
                    (0 until text.lineCount).any { text.isLineEllipsized(it) || text.getLineRight(it) > text.size.width + 1 }
                val broken = (0 until text.lineCount - 1).map { text.getLineEnd(it) }.any { !words[it - 1].isWhitespace() && !words[it].isWhitespace() }
                val left = node.positionInRoot.x
                val outside = left < -0.5f || left + node.size.width > w * compose.density.density + 0.5f
                if (cut || broken || outside) wrong += "$each, $w dp, $size: $words" + (if (cut) " is cut" else "") + (if (broken) " is broken inside a word" else "") + (if (outside) " is outside" else "")
            }
        }
        assertEquals("", wrong.joinToString("\n"))
    }

    @Test
    @Config(qualifiers = "w412dp-h900dp")
    fun `TalkBack reads every name of the bar, and the chosen label is always written`() {
        var width by mutableStateOf(320)
        var scale by mutableStateOf(1f)
        var chosen by mutableStateOf(Place.Today)
        compose.setContent {
            CompositionLocalProvider(LocalDensity provides Density(LocalDensity.current.density, scale)) {
                DincharyaTheme { Box(Modifier.width(width.dp)) { MainBar(chosen, { chosen = it }) } }
            }
        }
        for (w in listOf(320, 360, 412)) for (size in listOf(1f, 1.3f, 2f)) {
            width = w; scale = size
            for (name in listOf("Calendar", "Assistant", "Areas", "Settings", "Today")) {
                compose.onNode(hasClickAction() and (hasText(name) or hasContentDescription(name))).performClick()
                compose.onNode(hasClickAction() and hasText(name)).assertIsSelected().assertHeightIsAtLeast(48.dp).assertWidthIsAtLeast(48.dp)
                for (other in listOf("Calendar", "Assistant", "Areas", "Settings", "Today"))
                    compose.onNode(hasClickAction() and (hasText(other) or hasContentDescription(other))).assertExists()
            }
            val written = compose.onAllNodes(hasClickAction() and SemanticsMatcher.keyIsDefined(SemanticsProperties.Text)).fetchSemanticsNodes().size
            if (size == 1f) assertEquals(5, written)
            if (size == 2f) assertEquals(1, written)
        }
    }

    @Test
    fun `what runs comes before what follows, and the row says how long it takes`() {
        val (yoga, call, plumber, walk) = Samples.events
        assertEquals(plumber, nextEvent(Samples.events.reversed(), Samples.now))
        assertEquals(yoga, nextEvent(Samples.events, Samples.today.atTime(6, 30)))
        assertEquals(call, nextEvent(Samples.events, Samples.today.atTime(6, 46)))
        assertEquals(walk, nextEvent(Samples.events, walk.start))
        assertEquals(null, nextEvent(Samples.events, Samples.today.atTime(20, 0)))
        show { Samples.Next() }
        says("Next up, 1:00 PM, Call the plumber, in 40 min")
        says("Running now, 7:00 PM, Study: Statistics, now, to 7:45 PM, next topic Sampling")
        says("Next up, Sat, 6 Mar, 6:00 AM, Yoga")
    }

    @Test
    fun `Hindi and Hinglish come from the saved language, not from the phone`() {
        var language by mutableStateOf(Language.Hindi)
        compose.setContent { DincharyaTheme(false, language) { Column { SectionTitle(words().weekday(Samples.today) + " " + words().day(Samples.today)); PartOff(Part.Bills) } } }
        says("गुरुवार 4 मार्च")
        says("बिल बंद हैं")
        language = Language.Hinglish
        says("Guruvar 4 March")
        says("Bill band hain")
        says("/settings vittiya on")
        val marks = compose.onNodeWithText("Bill band hain").fetchSemanticsNode().config[SemanticsProperties.Text].single().spanStyles
        assertEquals("en-IN", marks.single().item.localeList!![0].toLanguageTag())
    }

    @Test
    fun `dates, amounts and times`() = show {
        val words = words()
        assertEquals(
            listOf("₹0", "₹999", "₹1,240.50", "₹36,000", "₹1,24,000", "₹1,23,45,678"),
            listOf(0L, 99_900, 124_050, 3_600_000, 12_400_000, 1_234_567_800).map(words::rupees),
        )
        assertEquals(listOf("45 min", "2 h", "1 h 10 min"), listOf(45, 120, 70).map(words::duration))
        val today = Samples.today
        assertEquals(listOf("yesterday", "today", "tomorrow", "Sat, 6 Mar"), (-1L..2L).map { words.relative(today.plusDays(it), today) })
        assertEquals("Sat, 1 Jan 2028", words.relative(java.time.LocalDate.of(2028, 1, 1), today))
        assertEquals("12:05 AM", words.time(java.time.LocalTime.of(0, 5)))
    }

    @Test
    fun `loading waits 300 ms, and says more after 5 s`() {
        compose.mainClock.autoAdvance = false
        show { Screen({ PartTopBar("Bills") }, ScreenState.Loading, Samples.today, {}, {}) { _: Unit -> } }
        compose.mainClock.advanceTimeBy(200)
        compose.onNodeWithTag("loading").assertDoesNotExist()
        compose.mainClock.advanceTimeBy(300)
        compose.onNodeWithTag("loading").assertIsDisplayed()
        compose.onNodeWithText("Still loading.").assertDoesNotExist()
        compose.mainClock.advanceTimeBy(5_000)
        compose.onNodeWithText("Still loading.").assertIsDisplayed()
    }

    @Test
    fun `each state has its words and its way out`() {
        var state by mutableStateOf<ScreenState<Unit>>(ScreenState.NotSaved())
        var refreshed = 0
        var connected = 0
        show { Screen({}, state, Samples.today, { refreshed++ }, { connected++ }) { SectionTitle("saved data") } }
        says("This was not saved on the phone. It needs the connection to the laptop.")
        compose.onNodeWithText("Try again").performClick()
        state = ScreenState.NotSaved("No saved list for today."); says("No saved list for today.")
        state = ScreenState.Unreadable; says("The laptop answered, but this could not be read.")
        compose.onNodeWithText("Try again").performClick()
        state = ScreenState.Ready(Unit, DataStatus(unreadable = true, offlineAsOf = Samples.today.minusDays(1).atTime(8, 10)))
        says("saved data"); says("The laptop answered, but this could not be read."); says("Offline · as of Wed, 3 Mar, 8:10 AM")
        state = ScreenState.NoToken; says("This phone is not connected to your laptop yet.")
        compose.onNodeWithText("Connect").performClick()
        assertEquals(2 to 1, refreshed to connected)
    }

    @Test
    fun `a hidden amount shows after a tap, only this one`() {
        show { Column { PaidRow("Internet", 2, 199_800, true); PaidRow("Rent", 2, 3_600_000, true) } }
        compose.onNodeWithText("₹1,998").assertDoesNotExist()
        compose.onAllNodes(SemanticsMatcher.expectValue(SemanticsProperties.ContentDescription, listOf("Amount hidden")))[0].performClick()
        says("₹1,998")
        compose.onNodeWithText("₹36,000").assertDoesNotExist()
    }

    @Test
    fun `Copy takes the sentence exactly as it is`() {
        show { CopyCommand("Move Dentist tomorrow to 5 PM") }
        compose.onNodeWithText("Copy").assertHeightIsAtLeast(48.dp).performClick()
        says("Copied")
        val clipboard = ApplicationProvider.getApplicationContext<Context>().getSystemService(ClipboardManager::class.java)
        assertEquals("Move Dentist tomorrow to 5 PM", clipboard.primaryClip!!.getItemAt(0).text.toString())
    }

    @Test
    fun `an answer leads on, and its amounts follow the switch`() {
        val links = mutableListOf<String>()
        val questions = mutableListOf<String>()
        show { Samples.Assistant(AnswerActions(links::add, questions::add)) }
        says("You, 12:04 PM: What do I have tomorrow?")
        compose.onNode(hasText("bill, ₹ ••••", substring = true)).performClick()
        compose.onNode(hasText("bill, ₹999", substring = true)).assertExists()
        compose.onNodeWithText("Open 5 March").performClick()
        compose.onNodeWithText("Yesterday").performClick()
        assertEquals(listOf("calendar/day/2027-03-05"), links)
        assertEquals(listOf("What did I have yesterday?"), questions)
    }

    @Test
    fun `a long answer opens in place`() {
        show { AnswerItem(listOf(TextBlock((1..24).joinToString("\n") { "line $it" }, Language.English), UnknownBlock), false, AnswerActions({}, {})) }
        compose.onNode(hasText("line 13", substring = true)).assertDoesNotExist()
        compose.onNodeWithText("Show all 24 lines").performClick()
        compose.onNode(hasText("line 24", substring = true)).assertExists()
        says("Update the app to see this.")
    }

    @Test
    fun `Send is always there, off without text, and a question has at most 1000 characters`() {
        var text by mutableStateOf("")
        var sent = ""
        show { AskField(text, { text = it }, { sent = text }) }
        compose.onNodeWithContentDescription("Send").assertIsNotEnabled()
        compose.onNodeWithContentDescription("Ask or write a change").performTextInput("a".repeat(1_200))
        compose.onNodeWithContentDescription("Send").performClick()
        assertEquals(1_000, sent.length)
    }

    @Test
    fun `no answer after 10 s offers to ask again`() {
        compose.mainClock.autoAdvance = false
        var again = 0
        show { Conversation(listOf(Exchange("1", Samples.now, "Kal?", null)), Samples.today, false, AnswerActions({}, {}), { again++ }) {} }
        compose.mainClock.advanceTimeBy(9_000)
        compose.onNodeWithText("No answer yet.").assertDoesNotExist()
        compose.mainClock.advanceTimeBy(2_000)
        compose.onNodeWithText("Try again").performClick()
        compose.waitForIdle()                                            // the change of state reaches the composition
        compose.mainClock.advanceTimeBy(100)
        assertEquals(1, again)
        compose.onNodeWithText("No answer yet.").assertDoesNotExist()
    }

    @Test
    fun `appearance and amounts are kept on the phone`() {
        val context = ApplicationProvider.getApplicationContext<Context>()
        val phone = StoredPhoneChoices(context)
        show { Column { PhoneSettingsRows(phone) } }
        compose.onNodeWithText("Dark").performClick().assertIsSelected()
        compose.onNode(hasText("Show bill amounts", substring = true)).performClick()
        val next = StoredPhoneChoices(context)
        assertEquals(Appearance.Dark to false, next.appearance.value to next.showAmounts.value)
    }

    @Test
    fun `text on the bar colour is not written in the colour of an error`() {
        var color: Color? = null
        var error: Color? = null
        show { Surface(color = MaterialTheme.colorScheme.surfaceContainer) { color = LocalContentColor.current; error = MaterialTheme.colorScheme.error } }
        compose.runOnIdle { assertNotEquals(error, color) }
    }

    @Test
    @Config(qualifiers = "+hi")
    fun `before the first connection a Hindi phone gives Hindi`() {
        compose.setContent { DincharyaTheme { SectionTitle(words().month(java.time.YearMonth.of(2027, 3))) } }
        compose.onNode(isHeading()).assertTextEquals("मार्च 2027")
    }
}
