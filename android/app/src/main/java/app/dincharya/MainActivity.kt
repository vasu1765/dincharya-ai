package app.dincharya

import android.app.UiModeManager
import android.graphics.Color
import android.os.Build
import android.os.Bundle
import android.view.WindowManager
import androidx.activity.ComponentActivity
import androidx.activity.SystemBarStyle
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.lifecycleScope
import app.dincharya.change.Changes
import app.dincharya.change.LocalChanges
import app.dincharya.change.RemindersOfThisPhone
import app.dincharya.data.AppData
import app.dincharya.data.Appearance
import app.dincharya.reminders.Reminders
import app.dincharya.ui.App
import app.dincharya.ui.Language
import app.dincharya.ui.Screens
import app.dincharya.ui.loaded
import app.dincharya.ui.settings.isDark
import app.dincharya.ui.theme.DincharyaTheme
import kotlinx.coroutines.launch

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        @Suppress("DEPRECATION")                                        // before Android 11 the keyboard is known only with it
        window.setSoftInputMode(WindowManager.LayoutParams.SOFT_INPUT_ADJUST_RESIZE)
        val data = AppData.of(this)
        if (Build.VERSION.SDK_INT >= 31) lifecycleScope.launch {         // the phone keeps it for the window before the first frame
            val phone = getSystemService(UiModeManager::class.java)
            data.choices.appearance.collect {
                phone.setApplicationNightMode(when (it) {
                    Appearance.Phone -> UiModeManager.MODE_NIGHT_AUTO   // for one app this means: as the phone
                    Appearance.Light -> UiModeManager.MODE_NIGHT_NO
                    Appearance.Dark -> UiModeManager.MODE_NIGHT_YES
                })
            }
        }
        val changes = Changes.of(this, data) { RemindersOfThisPhone(applicationContext) }
        setContent {
            CompositionLocalProvider(LocalChanges provides changes) { DincharyaApp(data) { dark ->                                 // the clock and the battery stay readable
                // not `auto`: with it Android lays its own light strip behind its three buttons, also in the dark app
                val bars = if (dark) SystemBarStyle.dark(Color.TRANSPARENT) else SystemBarStyle.light(Color.TRANSPARENT, Color.TRANSPARENT)
                enableEdgeToEdge(bars, bars)
            } }
        }
    }

    /** What was changed elsewhere, and whether this phone may still ring. */
    override fun onStart() {
        super.onStart()
        Reminders.refreshSoon(this)
    }
}

/** The app in the appearance of this phone and the saved language. A language changed in Telegram shows after the next refresh. */
@Composable
fun DincharyaApp(data: AppData, onDark: (Boolean) -> Unit = {}) {
    val appearance by data.choices.appearance.collectAsStateWithLifecycle()
    val language by data.choices.language.collectAsStateWithLifecycle()
    val settings by loaded(data) { data.repository.settings() }
    val dark = appearance.isDark()
    LaunchedEffect(dark) { onDark(dark) }
    LaunchedEffect(settings.data?.language) { settings.data?.let { data.choices.setLanguage(it.language) } }
    DincharyaTheme(dark, Language.of(language) ?: Language.ofPhone()) { App(remember(data) { Screens.of(data) }) }
}
