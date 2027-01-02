package app.dincharya.e2e

import android.content.Context
import androidx.test.core.app.ActivityScenario
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import app.dincharya.MainActivity
import app.dincharya.data.AppData
import app.dincharya.data.Appearance
import org.junit.Test
import org.junit.runner.RunWith

/** For android-tools/start_window.py only: sets the appearance as the owner would (-e appearance Dark), or puts the earlier one back (before). */
@RunWith(AndroidJUnit4::class)
class AppearanceStep {
    @Test
    fun set() {
        val wanted = InstrumentationRegistry.getArguments().getString("appearance") ?: return
        val app = InstrumentationRegistry.getInstrumentation().targetContext
        val choices = AppData.of(app).choices
        val kept = app.getSharedPreferences("before-look", Context.MODE_PRIVATE)
        ActivityScenario.launch(MainActivity::class.java).use {
            if (wanted == "before") {
                kept.getString("appearance", null)?.let { choices.setAppearance(Appearance.valueOf(it)) }
                app.deleteSharedPreferences("before-look")
            } else {
                if (!kept.contains("appearance")) kept.edit().putString("appearance", choices.appearance.value.name).commit()
                choices.setAppearance(Appearance.valueOf(wanted))
            }
            Thread.sleep(1_500)                                          // written, and told to the phone
        }
    }
}
