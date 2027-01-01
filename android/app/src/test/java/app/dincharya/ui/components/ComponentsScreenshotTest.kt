package app.dincharya.ui.components

import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Surface
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.Modifier
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onRoot
import androidx.compose.ui.unit.Density
import app.dincharya.data.FakePhoneChoices
import app.dincharya.ui.App
import app.dincharya.ui.Language
import app.dincharya.ui.Screens
import app.dincharya.ui.assertPicture
import app.dincharya.ui.settings.PhoneSettingsRows
import app.dincharya.ui.theme.DincharyaTheme
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

/** The components with the invented data of screens.html. The screens themselves have their own pictures. */
@RunWith(RobolectricTestRunner::class)
class ComponentsScreenshotTest {
    @get:Rule
    val compose = createComposeRule()

    private fun picture(name: String, dark: Boolean = false, language: Language = Language.English, text: Float = 1f, content: @Composable () -> Unit) {
        compose.setContent {
            CompositionLocalProvider(LocalDensity provides Density(LocalDensity.current.density, text)) {
                DincharyaTheme(dark, language) { Surface { content() } }
            }
        }
        compose.onRoot().assertPicture("components-$name")
    }

    private val today = Screens(today = { Samples.Today() })

    @Test fun todayLight() = picture("today-light") { App(today) }
    @Test fun todayDark() = picture("today-dark", true) { App(today) }
    @Test fun todayOfflineHinglish() = picture("today-offline-hinglish", true, Language.Hinglish) { App(Screens(today = { Samples.Today(true) })) }
    @Test fun todayLarge() = picture("today-200", text = 2f) { App(today) }
    @Test @Config(qualifiers = "+h1000dp") fun dayHindi() = picture("day-hindi", language = Language.Hindi) { Samples.Day() }
    @Test @Config(qualifiers = "+h840dp") fun monthLight() = picture("month-light") { Samples.Month() }
    @Test @Config(qualifiers = "+h840dp") fun monthDark() = picture("month-dark", true) { Samples.Month() }
    @Test @Config(qualifiers = "+h1100dp") fun monthLarge() = picture("month-200", text = 2f) { Samples.Month() }
    @Test @Config(qualifiers = "+h1300dp") fun routinesLarge() = picture("routines-200", text = 2f) { Samples.Routines() }
    @Test fun routinesDark() = picture("routines-dark", true) { Samples.Routines() }
    @Test @Config(qualifiers = "+h1560dp") fun partsLight() = picture("parts-light") { Samples.LearningAndBills() }
    @Test @Config(qualifiers = "+h1560dp") fun partsDark() = picture("parts-dark", true) { Samples.LearningAndBills() }
    @Test fun assistantLight() = picture("assistant-light") { Samples.Assistant() }
    @Test fun assistantOfflineDark() = picture("assistant-offline-dark", true) { Samples.AssistantOffline() }
    @Test @Config(qualifiers = "+h1560dp") fun statesLight() = picture("states-light") { Samples.States() }
    @Test @Config(qualifiers = "+h1560dp") fun statesHindiDark() = picture("states-hindi-dark", true, Language.Hindi) { Samples.States() }

    @Test @Config(qualifiers = "+h2900dp") fun statesLarge() = picture("states-200", text = 2f) { Samples.States() }

    @Test @Config(qualifiers = "w412dp-h2500dp") fun bars() = picture("bars") { Samples.Bars() }
    @Test @Config(qualifiers = "w412dp-h2500dp") fun barsHindi() = picture("bars-hindi-dark", true, Language.Hindi) { Samples.Bars() }
    @Test @Config(qualifiers = "w412dp-h2500dp") fun barsHinglish() = picture("bars-hinglish", language = Language.Hinglish) { Samples.Bars() }
    @Test @Config(qualifiers = "w320dp-h900dp") fun monthNarrow() = picture("month-320") { Samples.Month() }
    @Test @Config(qualifiers = "w320dp-h1300dp") fun monthNarrowLarge() = picture("month-320-200-hinglish-dark", true, Language.Hinglish, 2f) { Samples.Month() }
    @Test @Config(qualifiers = "w320dp-h320dp") fun next() = picture("next") { Samples.Next() }
    @Test @Config(qualifiers = "w320dp-h700dp") fun nextLarge() = picture("next-200-hindi-dark", true, Language.Hindi, 2f) { Samples.Next() }

    @Test
    fun settingsLight() = picture("settings-light") {
        val phone = FakePhoneChoices()
        Column(Modifier.verticalScroll(rememberScrollState())) {
            SettingsGroup("Connection") {
                FactRow("Laptop", "Connected")
                FactRow("Token", "saved on this phone")
                LinkRow("Connect again", {})
            }
            RowDivider()
            SettingsGroup("On this phone") {
                PhoneSettingsRows(phone)
                ActionRow("Delete saved data", "Saved today, 12:10 PM. The laptop keeps everything", {})
            }
        }
    }
}
