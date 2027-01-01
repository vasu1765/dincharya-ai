package app.dincharya.data

import android.content.Context
import androidx.test.core.app.ApplicationProvider
import javax.crypto.spec.SecretKeySpec
import okhttp3.HttpUrl.Companion.toHttpUrl
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner

/** The laptop has no Android Keystore, so the key is a plain one here; KeystoreTest uses the real one on the phone. */
fun testKey(fill: Int = 1) = SecretKeySpec(ByteArray(32) { fill.toByte() }, "AES")

@RunWith(RobolectricTestRunner::class)
class ConnectionTest {
    private val app = ApplicationProvider.getApplicationContext<Context>()
    private fun store(fill: Int = 1) = ConnectionStore(app) { testKey(fill) }

    @Test
    fun `the token comes back and is not readable in the file`() {
        store().save("http://127.0.0.1:8788", "invented-token")
        assertEquals("http://127.0.0.1:8788", store().address())
        assertEquals("invented-token", store().token())
        val file = app.getSharedPreferences("connection", Context.MODE_PRIVATE).all.toString()
        assertFalse(file.contains("invented-token"))
    }

    @Test
    fun `without a token, or with a lost key, there is none`() {
        assertEquals(USUAL_ADDRESS, store().address())
        assertNull(store().token())
        store().save("http://127.0.0.1:8788", "invented-token")
        assertNull(store(fill = 2).token())
        store().forgetToken()
        assertNull(store().token())
        assertEquals("http://127.0.0.1:8788", store().address())
    }

    @Test
    fun `a connection does not print its token`() =
        assertFalse(Connection("http://127.0.0.1/".toHttpUrl(), "invented-token").toString().contains("invented"))

    @Test
    fun `plain HTTP goes only to this phone, and only where the build permits it`() {
        fun address(text: String, plain: Boolean = true) = laptopAddress(text, { plain })?.toString()
        assertEquals("http://127.0.0.1:8787/", address(USUAL_ADDRESS))
        assertEquals("http://127.0.0.1:8787/", address(" 127.0.0.1:8787 "))
        assertEquals("https://laptop.example/", address("https://laptop.example", plain = false))
        assertNull(address(USUAL_ADDRESS, plain = false))
        for (bad in listOf("", "http://192.168.1.5:8787", "http://laptop.example", "http://a@127.0.0.1", "http://127.0.0.1/v1", "ftp://127.0.0.1", "http://127.0.0.1:x"))
            assertNull(bad, address(bad))
        assertTrue(isToken("aB3_-") && !isToken("") && !isToken("a b") && !isToken("ä"))
    }

    @Test
    fun `the choices of the phone stay after a restart`() {
        StoredPhoneChoices(app).run {
            assertEquals(Appearance.Phone to true, appearance.value to showAmounts.value)
            assertNull(language.value)
            setAppearance(Appearance.Dark)
            setShowAmounts(false)
            setLanguage(Language.Hinglish)
            assertEquals(Appearance.Dark to false, appearance.value to showAmounts.value)
        }
        StoredPhoneChoices(app).run {
            assertEquals(Triple(Appearance.Dark, false, Language.Hinglish), Triple(appearance.value, showAmounts.value, language.value))
        }
    }
}
