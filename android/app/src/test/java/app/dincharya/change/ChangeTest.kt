package app.dincharya.change

import android.content.Context
import androidx.lifecycle.SavedStateHandle
import androidx.test.core.app.ApplicationProvider
import app.dincharya.data.FakeCalls
import app.dincharya.data.FakeCalls.Companion.done
import app.dincharya.data.FakeCalls.Companion.offline
import app.dincharya.data.FakeCalls.Companion.preview
import app.dincharya.data.FakeCalls.Companion.refused
import app.dincharya.data.FakeCalls.Companion.unknown
import app.dincharya.data.FakeCalls.Companion.waiting
import app.dincharya.data.exampleClock
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.test.TestScope
import kotlinx.coroutines.test.advanceTimeBy
import kotlinx.coroutines.test.advanceUntilIdle
import kotlinx.coroutines.test.runCurrent
import kotlinx.coroutines.test.runTest
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.jsonPrimitive
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner

/** DESIGN section 5: no second tap, lost answer or restart makes a second change. */
@OptIn(ExperimentalCoroutinesApi::class)
@RunWith(RobolectricTestRunner::class)
class ChangeTest {
    private val laptop = FakeCalls()
    private val store = ApplicationProvider.getApplicationContext<Context>().getSharedPreferences("changes", Context.MODE_PRIVATE)
    private val unfinished = Unfinished(store)
    private val handle = SavedStateHandle()
    private var saved = 0
    private val fields = JsonObject(mapOf("schedule_id" to JsonPrimitive("Walk")))

    private fun TestScope.change(list: Unfinished = unfinished) = Change(Changes(laptop, list, scope = backgroundScope), backgroundScope, exampleClock, handle) { saved++ }
    private fun TestScope.shown(): Change = change().also { it.start("schedule.pause", fields, "Walk"); runCurrent(); assertEquals("Walk", it.state.preview!!.title) }

    @Test
    fun `preview, confirm, saved, and exactly the shown preview is confirmed`() = runTest {
        val one = shown()
        one.confirm(); runCurrent()
        assertEquals("created", one.state.saved!!.outcome)
        assertEquals(listOf("preview-1", "1", "d"), listOf("preview_id", "revision", "digest").map { laptop.sent[1].fields[it]!!.jsonPrimitive.content })
        assertEquals(1, saved); assertTrue(unfinished.list.value.isEmpty())
    }

    @Test
    fun `two taps are one action`() = runTest {
        val one = change()
        one.start("schedule.pause", fields); one.start("schedule.pause", fields); runCurrent()
        one.confirm(); one.confirm(); runCurrent()
        one.confirm(); runCurrent()
        assertEquals(2, laptop.sent.size); assertEquals(1, laptop.saved.size)
    }

    @Test
    fun `waiting is not failed`() = runTest {
        laptop.next += listOf(waiting, waiting, done(preview("pause", "Walk", null)))
        val one = change()
        one.start("schedule.pause", fields); runCurrent()
        assertEquals(Work.Busy, one.state.work); assertNull(one.state.trouble)
        advanceTimeBy(2_100)
        assertEquals(1, laptop.sent.size); assertEquals("Walk", one.state.preview!!.title)
    }

    @Test
    fun `offline nothing was handed in, and the next tap has the same id`() = runTest {
        laptop.next += offline
        val one = change()
        one.start("schedule.pause", fields); runCurrent()
        assertEquals(Trouble.Offline, one.state.trouble); assertEquals(Work.Idle, one.state.work)
        advanceTimeBy(60_000); assertEquals(1, laptop.sent.size)         // never again by itself
        one.start("schedule.pause", fields); runCurrent()
        assertEquals(1, laptop.sent.map { it.id }.toSet().size)
    }

    @Test
    fun `with the bot off nothing was handed in, and the same id may go again`() = runTest {
        val one = shown()
        laptop.next += FakeCalls.botOff
        one.confirm(); runCurrent()
        assertEquals(Trouble.BotOff, one.state.trouble); assertEquals("Walk", one.state.preview!!.title); assertTrue(unfinished.list.value.isEmpty())
        advanceTimeBy(60_000); assertEquals(2, laptop.sent.size)         // never again by itself
        one.confirm(); runCurrent()
        assertEquals(laptop.sent[1].id, laptop.sent[2].id); assertEquals("created", one.state.saved!!.outcome)
    }

    @Test
    fun `another content has another id`() = runTest {
        laptop.next += offline
        val one = change()
        one.start("schedule.pause", fields); runCurrent()
        one.start("schedule.cancel", fields); runCurrent()
        assertEquals(2, laptop.sent.map { it.id }.toSet().size)
    }

    @Test
    fun `a lost answer after Confirm is asked for, not sent again`() = runTest {
        val one = shown()
        laptop.next += listOf(unknown, unknown, done(FakeCalls.SAVED))
        one.confirm(); runCurrent()
        assertEquals(Work.Unsure, one.state.work); assertEquals("Walk", unfinished.list.value.single().title)
        one.confirm(); runCurrent(); assertEquals(2, laptop.sent.size)
        one.askNow(); runCurrent(); assertEquals(1, laptop.looked.size)
        advanceTimeBy(20_000)
        assertEquals("created", one.state.saved!!.outcome); assertEquals(2, laptop.sent.size); assertTrue(unfinished.list.value.isEmpty())
    }

    @Test
    fun `a Confirm that never arrived can be pressed again with the same id`() = runTest {
        val one = shown()
        laptop.next += unknown                                           // and then the laptop does not know it
        one.confirm(); runCurrent(); advanceTimeBy(5_000)
        assertEquals(Trouble.Offline, one.state.trouble); assertEquals("Walk", one.state.preview!!.title)
        one.confirm(); runCurrent()
        assertEquals(laptop.sent[1].id, laptop.sent[2].id); assertEquals("created", one.state.saved!!.outcome)
    }

    @Test
    fun `after the end of the app it asks with the kept id`() = runTest {
        val one = shown()
        laptop.next += listOf(unknown, unknown, unknown)
        one.confirm(); runCurrent()
        laptop.next.clear(); laptop.next += done(FakeCalls.SAVED)
        val restored = change(Unfinished(store)); runCurrent()
        assertEquals(laptop.sent[1].id, laptop.looked.last()); assertEquals("created", restored.state.saved!!.outcome); assertEquals(2, laptop.sent.size)
    }

    @Test
    fun `a closed app keeps what is not known`() = runTest {
        val one = shown()
        laptop.next += unknown
        one.confirm(); runCurrent()
        assertEquals(listOf(Unfinished.One(laptop.sent[1].id, "Walk")), Unfinished(store).list.value)
    }

    @Test
    fun `not run in time is a new id for the next tap`() = runTest {
        val one = shown()
        laptop.next += refused("not_executed")
        one.confirm(); runCurrent()
        assertEquals(Trouble.NotRun, one.state.trouble)
        one.confirm(); runCurrent()
        assertNotEquals(laptop.sent[1].id, laptop.sent[2].id); assertEquals("created", one.state.saved!!.outcome)
    }

    @Test
    fun `an expired or changed preview gives the new one, and only that can be confirmed`() = runTest {
        for (code in listOf("expired", "changed")) {
            val one = shown()
            laptop.next += refused(code, preview = preview("pause", "Walk", null, id = "preview-2"))
            one.confirm(); runCurrent()
            assertEquals("preview-2", one.state.preview!!.previewId); assertEquals(0, saved)
            assertEquals(if (code == "expired") Trouble.Expired else Trouble.Changed, one.state.trouble)
        }
    }

    @Test
    fun `back to the form and a new preview takes the place of the old one`() = runTest {
        val one = shown()
        one.backToForm(); assertNull(one.state.preview)
        one.start("schedule.pause", fields); runCurrent()
        assertEquals("preview-1", laptop.sent[1].fields["replaces"]!!.jsonPrimitive.content)
    }

    @Test
    fun `what was answered elsewhere, is gone or cannot be read is said`() = runTest {
        for ((code, trouble) in mapOf(
            "declined" to Trouble.Closed, "superseded" to Trouble.Closed, "not_found" to Trouble.Gone, "internal" to Trouble.Internal, "past" to Trouble.Refused,
        )) {
            val one = shown()
            laptop.next += refused(code, "The time is over.")
            one.confirm(); runCurrent()
            assertEquals(trouble, one.state.trouble); assertNull(one.state.saved)
        }
        val one = shown()
        laptop.next += done("""{"type":"something new"}""")
        one.confirm(); advanceUntilIdle()
        assertEquals(Trouble.Internal, one.state.trouble)
    }

    @Test
    fun `a preview that cannot be saved is not confirmed`() = runTest {
        laptop.next += done(preview("create", "Walk", null, confirm = false))
        val one = change()
        one.start("schedule.create", fields); runCurrent()
        one.confirm(); runCurrent()
        assertEquals(1, laptop.sent.size)
    }
}
