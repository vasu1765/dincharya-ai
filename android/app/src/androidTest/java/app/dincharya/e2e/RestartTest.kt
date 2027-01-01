package app.dincharya.e2e

import androidx.test.ext.junit.runners.AndroidJUnit4
import app.dincharya.R
import app.dincharya.data.AnswerStore
import java.time.Instant
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Assume.assumeTrue
import org.junit.Test
import org.junit.runner.RunWith

/** e2e.py runs it after ReadOnlyJourneyTest in a new process: what the phone kept, what it said in its log, and the end. */
@RunWith(AndroidJUnit4::class)
class RestartTest : Journey() {
    @Test
    fun aNewProcessKeepsConnectionAndListAndForgetsBoth() {
        assumeTrue("only with e2e.py --backend", token.isNotEmpty())
        try {
            backend("api off")
            compose.activityRule.scenario.recreate()
            see(word(R.string.offline) + " · ", "Walk")
            assertFalse("the token stands in the answers", AnswerStore(app).run { paths("").any { load(it).orEmpty().contains(token) } })
        } finally {
            backend("api on")
            runBlocking { data.connections.forgetToken() }
        }
        try {
            see(word(R.string.no_token))
            assertFalse(runBlocking { data.connections.state.first { it?.hasToken == false }!!.hasToken })
            AnswerStore(app).use { assertNull("saved answers stay after the token is gone", it.newest()) }
        } finally { disconnect() }
    }

    /** An app may read its own lines. It looks at all that are still there, also those of the process before. */
    @Test
    fun theLogHasNeitherNamesNorToken() {
        val log = Runtime.getRuntime().exec(arrayOf("logcat", "-d")).inputStream.bufferedReader().readText()
        assertTrue("no log to read", log.isNotEmpty())
        assertFalse("the token stands in the log", token.isNotEmpty() && token in log)
        for (word in listOf("Electricity", "Algebra", "Ekadashi fast", "What went well")) assertFalse("in the log: $word", word in log)
    }
}

/** The real storage of this Android, without a backend. */
@RunWith(AndroidJUnit4::class)
class StorageTest {
    private val app = androidx.test.platform.app.InstrumentationRegistry.getInstrumentation().targetContext

    @Test
    fun anAnswerIsReplacedWhole() {
        app.deleteDatabase("test.db")
        try {
            AnswerStore(app, "test.db").use { it.save("today", "old", Instant.ofEpochSecond(1)) }
            AnswerStore(app, "test.db").use {
                it.save("today", "new ".repeat(50_000), Instant.ofEpochSecond(2))
                it.save("bills", "{}", Instant.ofEpochSecond(1))
            }
            AnswerStore(app, "test.db").use {
                assertTrue(it.load("today") == "new ".repeat(50_000))
                assertNotNull(it.savedAt("bills"))
                it.clear()
                assertNull(it.newest())
            }
        } finally { app.deleteDatabase("test.db") }
    }
}
