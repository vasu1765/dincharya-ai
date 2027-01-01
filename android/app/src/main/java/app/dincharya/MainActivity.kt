package app.dincharya

import android.graphics.Color
import android.os.Bundle
import android.view.WindowManager
import androidx.activity.ComponentActivity
import androidx.activity.SystemBarStyle
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.compose.runtime.LaunchedEffect
import app.dincharya.ui.App
import app.dincharya.ui.Language
import app.dincharya.ui.settings.PhoneSettings
import app.dincharya.ui.theme.DincharyaTheme

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        @Suppress("DEPRECATION")                                        // before Android 11 the keyboard is known only with it
        window.setSoftInputMode(WindowManager.LayoutParams.SOFT_INPUT_ADJUST_RESIZE)
        val phone = PhoneSettings(applicationContext)
        setContent {
            val dark = phone.appearance.isDark()
            LaunchedEffect(dark) {                                       // the clock and the battery stay readable
                val bars = SystemBarStyle.auto(Color.TRANSPARENT, Color.TRANSPARENT) { dark }
                enableEdgeToEdge(bars, bars)
            }
            DincharyaTheme(dark, phone.language ?: Language.ofPhone()) { App() }
        }
    }
}
