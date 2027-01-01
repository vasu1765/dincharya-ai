package app.dincharya.data

import java.io.IOException
import kotlinx.coroutines.test.runTest
import mockwebserver3.MockResponse
import mockwebserver3.MockWebServer
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertThrows
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TestWatcher
import org.junit.runner.Description
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner

private const val TOKEN = "invented"

/** Example: HTTP against a fake server in the same process. */
@RunWith(RobolectricTestRunner::class)
class ApiTest {
    private val server = MockWebServer()

    @get:Rule
    val running = object : TestWatcher() {
        override fun starting(description: Description) = server.start()
        override fun finished(description: Description) = server.close()
    }

    private val api by lazy { Api(server.url("/"), TOKEN) }

    private fun answer(code: Int, body: String) = server.enqueue(MockResponse(code = code, body = body))

    @Test
    fun `asks with GET and the token`() = runTest {
        answer(200, "{}")
        assertEquals("{}", api.get("dashboard"))
        val asked = server.takeRequest()
        assertEquals("GET /v1/dashboard", "${asked.method} ${asked.url.encodedPath}")
        assertEquals("Bearer $TOKEN", asked.headers["Authorization"])
    }

    @Test
    fun `an error carries its number and no secret`() = runTest {
        answer(401, """{"error":{"code":"unauthorized","message":"x"}}""")
        val error = runCatching { api.get("health") }.exceptionOrNull() as ApiError
        assertEquals(401, error.status)
        assertFalse(error.toString().contains(TOKEN))
    }

    @Test
    fun `no laptop is an IOException`() {
        server.close()
        assertThrows(IOException::class.java) { runTest { api.get("health") } }
    }
}
