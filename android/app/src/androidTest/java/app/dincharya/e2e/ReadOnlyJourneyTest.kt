package app.dincharya.e2e

import androidx.activity.compose.setContent
import androidx.compose.ui.test.DeviceConfigurationOverride
import androidx.compose.ui.test.FontScale
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.hasContentDescription
import androidx.compose.ui.test.hasSetTextAction
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.isSelectable
import androidx.compose.ui.test.isToggleable
import androidx.compose.ui.test.onRoot
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performTextInput
import androidx.compose.ui.test.performTextReplacement
import androidx.compose.ui.test.performTouchInput
import androidx.compose.ui.test.swipeDown
import androidx.compose.ui.graphics.asAndroidBitmap
import androidx.compose.ui.test.captureToImage
import androidx.test.ext.junit.runners.AndroidJUnit4
import app.dincharya.DincharyaApp
import app.dincharya.R
import app.dincharya.core.IST
import app.dincharya.data.Appearance
import app.dincharya.data.Problem
import java.time.LocalDate
import kotlinx.coroutines.runBlocking
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith

/** DESIGN sections 2 to 4 with real answers. Each test stands alone; `full` of api_backend.py says what is invented. */
@RunWith(AndroidJUnit4::class)
class ReadOnlyJourneyTest : Journey() {
    private val today = LocalDate.now(IST)
    private val unpaid = "Electricity"

    @Before
    fun start() {
        connected()
        data.choices.setAppearance(Appearance.Phone)
        data.choices.setShowAmounts(true)
    }

    @After
    fun laptopIsBack() { if (token.isNotEmpty()) backend("api on") }

    @Test
    fun connectWithAddressAndToken() {
        runBlocking { data.connections.forgetToken() }
        see(word(R.string.no_token))
        tap(R.string.connect)
        tap(R.string.pair_typed)
        find(hasSetTextAction())
        compose.onAllNodes(hasSetTextAction())[0].performTextReplacement(address)
        compose.onAllNodes(hasSetTextAction())[1].performTextInput(token)
        tap(R.string.settings_test)
        see(word(R.string.settings_test_good))
        tap(R.string.settings_save)
        see(word(R.string.settings_saved))
        first(R.string.today)
        see("Walk")
    }

    @Test
    fun aWrongTokenShowsNothing() {
        see("Yoga")
        runBlocking {
            assertEquals(Problem.TokenRefused, data.connections.test(address, "invented-wrong-token").problem)
            data.connections.connect(address, "invented-wrong-token")
        }
        see(word(R.string.no_token))
        gone("Yoga")
    }

    @Test
    fun todayHasTheListAndTheParts() {
        press(count(R.plurals.earlier_today, 1, 1).substringAfter(' '))          // "earlier today", however many
        see("Call the bank", "Walk")
        for (part in listOf(R.string.learning, R.string.routines, R.string.bills, R.string.reflection)) see(word(part))
        see(unpaid)
        press("5:30 PM")                                                 // the row of Walk; its name also stands in Routines
        see(word(R.string.fact_reminders), word(R.string.at_start))
        back()
        see("Walk")
    }

    @Test
    fun sunriseIsTheMinuteThatTelegramSays() {
        val told = checkNotNull(Regex("Sunrise: (\\d+:\\d\\d [AP]M)").find(backend("say /panchang"))) { "no sunrise in the reply of the bot" }
        first(R.string.calendar)
        tap(R.string.view_day)
        see(word(R.string.sunrise, told.groupValues[1]))
    }

    @Test
    fun dayWeekAndMonthShowTheSameDentist() {
        first(R.string.calendar)
        tap(R.string.view_day)
        tap(R.string.day_after)
        see("Dentist", "4:15 PM")
        tap(R.string.view_week)
        see("Dentist")
        tap(R.string.view_month)
        see(count(R.plurals.appointments, 2, 2).substringAfter(' '))
    }

    @Test
    fun aMovedDateStandsAtItsNewTime() {
        first(R.string.calendar)
        tap(R.string.view_day)
        repeat(5) { tap(R.string.day_after) }
        see("8:15 AM")
        tap(R.string.day_before)
        gone("Yoga")
    }

    @Test
    fun allSchedulesLeadToOne() {
        first(R.string.calendar)
        tap(R.string.all_schedules)
        see("Puja at home", "Library", "Evening class")
        press("Library")
        see("11:00 AM")
        back()
        press("Dentist")
        see("4:15 PM")
    }

    @Test
    fun theAssistantAnswersAndChangesNothing() {
        first(R.string.assistant)
        ask("What is on tomorrow?")
        see("4:15 PM to 5:00 PM · Dentist")
        ask("Cancel Walk")
        see(word(R.string.not_saved_yet))
        first(R.string.today)
        see("Walk")
    }

    @Test
    fun everyPartOpens() {
        part(R.string.learning); see("Algebra", "Vectors")
        part(R.string.routines); see("Yoga", "Walk", "Sun salutations")
        part(R.string.bills); see(unpaid, "Internet")
        part(R.string.reflection); see("What went well today?", "What made me smile?")
    }

    @Test
    fun hiddenAmountsShowAfterATap() {
        part(R.string.bills)
        see("₹1,240.50")
        first(R.string.settings)
        find(hasText(word(R.string.show_amounts), substring = true) and isToggleable()).performClick()
        part(R.string.bills)
        see("Internet")
        gone("1,240.50")
        tap(R.string.amount_hidden)
        see("₹1,240.50")
    }

    @Test
    fun offlineKeepsTheListAndComesBack() {
        see("Walk")
        backend("api off")
        refresh()
        see(word(R.string.offline) + " · ", "Walk")
        first(R.string.assistant)
        ask("What is on tomorrow?")
        see(word(R.string.question_kept))
        backend("api on")
        first(R.string.today)
        refresh()
        gone(word(R.string.offline) + " · ", 30_000)
        see("Walk")
    }

    @Test
    fun whatTelegramConfirmsAppearsAfterPullingDown() {
        val title = "Haircut ${System.currentTimeMillis() % 100_000}"
        first(R.string.calendar)
        tap(R.string.all_schedules)
        see("Library")
        gone(title)
        backend("confirm Schedule $title on ${today.plusDays(3)} at 2:25 PM; none")
        refresh()
        see(title)
        backend("confirm Cancel $title")
        refresh()
        gone(title)
    }

    @Test
    fun lightAndDark() {
        see("Walk")
        fun brightness() = compose.onRoot().captureToImage().asAndroidBitmap().run {
            (0 until height step 40).sumOf { y -> android.graphics.Color.luminance(getPixel(2, y)).toDouble() } / (height / 40)
        }
        data.choices.setAppearance(Appearance.Light)
        compose.waitForIdle()
        val light = brightness()
        data.choices.setAppearance(Appearance.Dark)
        compose.waitForIdle()
        assertTrue("dark is not darker than light", brightness() < light / 3)
        find(says("Walk")).assertIsDisplayed()
        compose.waitUntil("a light strip behind the buttons of Android", 5_000) {
            compose.onRoot().captureToImage().asAndroidBitmap().run { android.graphics.Color.luminance(getPixel(2, height - 20)) < 0.1f }
        }
    }

    /** Twice the text size, inside the app only. The five entries and the parts stay readable and can be pressed. */
    @Test
    fun largeTextKeepsEverythingInReach() {
        compose.runOnUiThread {
            compose.activity.setContent { DeviceConfigurationOverride(DeviceConfigurationOverride.FontScale(2f)) { DincharyaApp(data) } }
        }
        see("Walk")
        part(R.string.bills)
        see(unpaid)
        part(R.string.learning)
        see("Vectors")
        for (label in listOf(R.string.calendar, R.string.assistant, R.string.settings, R.string.today)) {
            first(label)
            find((hasText(word(label)) or hasContentDescription(word(label))) and isSelectable()).assertIsDisplayed()
        }
    }

    private fun part(name: Int) {
        first(R.string.areas)
        press(word(name))
        title(name)
    }

    private fun ask(question: String) {
        find(hasSetTextAction()).performTextInput(question)
        tap(R.string.send)
    }

    private fun refresh() {
        compose.onRoot().performTouchInput { swipeDown(startY = height * 0.35f, endY = height * 0.85f, durationMillis = 400) }
        compose.waitForIdle()
    }
}
