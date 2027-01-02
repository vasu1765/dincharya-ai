package app.dincharya.ui.reflection

import android.view.WindowManager
import app.dincharya.ui.areas.ScreenTest
import org.junit.Assert.assertEquals
import org.junit.Test

class ReflectionTest : ScreenTest() {
    private val privacy = "Your writing stays in your notebook. Dincharya keeps only the questions and the marks."

    @Test
    fun `time, two counts, the questions and what is kept`() {
        show { ReflectionScreen(data(), way) }
        fact("One question a day at", "9:30 PM")
        fact("4", "Written")
        fact("1", "Not today")
        says("What went well today?", privacy)
    }

    @Test
    fun `without a time the questions stay, without questions there is an example`() {
        show { ReflectionScreen(data("reflection.off"), way) }
        says("No question is asked. To start, send this in Telegram:", "/chintan time 9:30 PM", "Nothing is recorded for these days.", "What went well today?")
        show { ReflectionScreen(data("reflection.empty"), way) }
        says("No questions yet.", "/chintan add What went well today?", privacy)
    }

    @Test
    fun `recent apps show no picture of this screen only`() {
        fun secure() = compose.runOnIdle { compose.activity.window.attributes.flags and WindowManager.LayoutParams.FLAG_SECURE != 0 }
        show { ReflectionScreen(data(), way) }
        assertEquals(true, secure())
        show {}
        assertEquals(false, secure())
    }
}
