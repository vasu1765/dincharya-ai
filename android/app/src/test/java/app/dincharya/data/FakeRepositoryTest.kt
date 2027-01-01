package app.dincharya.data

import java.time.LocalDate
import java.time.YearMonth
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.test.runTest
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** The examples through the interface of the screens. */
class FakeRepositoryTest {
    private val day = LocalDate.parse("2027-02-09")

    @Test
    fun `every call gives its example`() = runTest {
        val fake = FakeRepository()
        val all = with(fake) {
            listOf(
                today(), health(), agenda(day), schedules(), yesterday(), panchangDay(day), panchangDay(day.plusDays(1)),
                panchangMonth(YearMonth.of(2027, 2)), panchangMonth(YearMonth.of(2027, 3)), festivals(), festivals(2029),
                learning(), learningGoal("x"), routines(), routine("x"), bills(), bills(2026), reflection(), settings(),
            )
        }
        for (flow in all) flow.first().let { assertNotNull(it.data); assertNotNull(it.asOf); assertNull(it.problem) }
        assertEquals(3, fake.agenda(day).first().data!!.appointments.size)
        assertEquals(ReplyKind.Change, fake.ask("Move yoga to 8 AM tomorrow").data!!.kind)
        assertEquals(1, fake.conversation.value.size)
    }

    @Test
    fun `chosen files and states`() = runTest {
        assertEquals(false, FakeRepository("bills.off").bills().first().data!!.enabled)
        val offline = FakeRepository(saved = true, problem = Problem.NotReachable).today().first()
        assertTrue(offline.saved && offline.data != null)
        assertNull(FakeRepository(problem = Problem.NotReachable).today().first().data)
        assertNull(FakeRepository(loading = true).today().first().data)
    }
}
