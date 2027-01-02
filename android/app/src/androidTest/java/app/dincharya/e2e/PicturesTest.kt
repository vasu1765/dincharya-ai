package app.dincharya.e2e

import android.graphics.Bitmap
import androidx.activity.compose.setContent
import androidx.compose.ui.graphics.asAndroidBitmap
import androidx.compose.ui.test.DeviceConfigurationOverride
import androidx.compose.ui.test.FontScale
import androidx.compose.ui.test.captureToImage
import androidx.compose.ui.test.hasSetTextAction
import androidx.compose.ui.test.onRoot
import androidx.compose.ui.test.performTextInput
import androidx.test.ext.junit.runners.AndroidJUnit4
import app.dincharya.R
import app.dincharya.core.IST
import app.dincharya.ui.App
import app.dincharya.ui.Language
import app.dincharya.ui.Screens
import app.dincharya.ui.theme.DincharyaTheme
import java.io.File
import java.time.LocalDate
import org.junit.Test
import org.junit.runner.RunWith

/**
 * Pictures of the real app with the invented month, for looking at: android-tools/pictures.py takes them off the phone.
 * Only the app's own window is drawn, so nothing of the status bar is in them. Theme, language and size are set here, not in the phone.
 */
@RunWith(AndroidJUnit4::class)
class PicturesTest : Journey() {
    private val folder = File(app.filesDir, "pictures")
    private var variant = ""

    @Test
    fun light() {
        all(dark = false, Language.English, "en", 100)
        data.choices.setShowAmounts(false)
        first(R.string.areas)
        press(word(R.string.bills))
        find(says(word(R.string.amount_hidden)))
        picture("bills-hidden", "Internet")
    }

    @Test
    fun dark() = all(dark = true, Language.English, "en", 100)

    @Test
    fun hindi() = all(dark = false, Language.Hindi, "hi", 100)

    @Test
    fun largeText() = all(dark = false, Language.English, "en", 200)

    @Test
    fun largeHindiInTheDark() = all(dark = true, Language.Hindi, "hi", 200)

    private fun all(dark: Boolean, language: Language, name: String, size: Int) {
        connected()
        texts = textsOf("$name-IN")
        variant = "${if (dark) "dark" else "light"}-$name-$size"
        compose.runOnUiThread {
            compose.activity.setContent {
                DeviceConfigurationOverride(DeviceConfigurationOverride.FontScale(size / 100f)) {
                    DincharyaTheme(dark, language) { App(Screens.of(data)) }
                }
            }
        }
        picture("today", count(R.plurals.reminders_unsure, 1, 1), "Electricity")
        place(R.string.calendar)
        picture("calendar-month", count(R.plurals.appointments, 2, 2).substringAfter(' '), texts.getStringArray(R.array.tithis)[29])
        tap(R.string.view_day)
        tap(R.string.day_after)
        picture("calendar-day", word(R.string.indian_time), *if (size == 100) arrayOf("Yoga") else emptyArray())
        place(R.string.areas)
        picture("areas", word(R.string.bills))
        place(R.string.assistant)
        find(hasSetTextAction()).performTextInput(if (name == "hi") "आज क्या है?" else "What is on tomorrow?")
        tap(R.string.send)
        closeKeyboard()
        picture("assistant", if (name == "hi") "Call the bank" else "Dentist")
        place(R.string.settings)
        picture("settings", word(R.string.settings_token_saved))
        tap(R.string.reminders_title)
        picture("reminders", word(R.string.channel_phone))
        back()
        place(R.string.today)
        tap(R.string.add)
        closeKeyboard()
        picture("form", word(R.string.or_choose))
        find(hasSetTextAction()).performTextInput("Piano lesson on ${LocalDate.now(IST).plusDays(7)} at 5:10 PM for 30 minutes")
        closeKeyboard()
        tap(R.string.preview)
        picture("check", word(R.string.not_saved_yet), "Piano lesson")
        tap(R.string.dont_save)
    }

    /** Waits for the texts without scrolling, so that each picture shows the top of its screen. */
    private fun picture(screen: String, vararg shown: String) {
        for (text in shown) until("for the picture $screen: $text") { there(says(text)) }
        until("loaded: $screen") { !there(says(word(R.string.loading))) }
        Thread.sleep(700)                                                // the ripple of the last press ends
        compose.waitForIdle()
        folder.mkdirs()
        File(folder, "$screen-$variant.png").outputStream().use {
            compose.onRoot().captureToImage().asAndroidBitmap().compress(Bitmap.CompressFormat.PNG, 100, it)
        }
    }
}
