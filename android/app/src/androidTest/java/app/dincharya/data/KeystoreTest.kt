package app.dincharya.data

import android.content.Context
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Test
import org.junit.runner.RunWith

/** The real Android Keystore. Another file than the one of the app, so the saved connection stays. */
@RunWith(AndroidJUnit4::class)
class KeystoreTest {
    private val app = InstrumentationRegistry.getInstrumentation().targetContext

    @After
    fun clean() { app.deleteSharedPreferences("test") }

    @Test
    fun theTokenComesBackAndIsNotReadable() {
        ConnectionStore(app, "test").save(USUAL_ADDRESS, "invented")
        assertEquals("invented", ConnectionStore(app, "test").token())
        assertFalse(app.getSharedPreferences("test", Context.MODE_PRIVATE).all.toString().contains("invented"))
        ConnectionStore(app, "test").forgetToken()
        assertNull(ConnectionStore(app, "test").token())
    }
}
