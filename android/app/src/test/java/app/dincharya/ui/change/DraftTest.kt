package app.dincharya.ui.change

import app.dincharya.data.Schedule
import app.dincharya.data.ScheduleKind
import app.dincharya.data.ScheduleState
import app.dincharya.data.apiJson
import java.time.LocalDate
import java.time.LocalTime
import kotlinx.serialization.json.jsonObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** The form in the words of WRITES section 2. */
class DraftTest {
    private val day = LocalDate.of(2027, 3, 5)
    private val base = Draft("Walk", day, LocalTime.of(17, 30))
    private fun json(text: String) = apiJson.parseToJsonElement(text).jsonObject
    private fun repeat(draft: RepeatDraft, date: LocalDate? = null) = draft.json(date)

    @Test
    fun `only a line is a sentence, and a choice makes it the name`() {
        assertTrue(Draft("Dentist tomorrow 4 pm").isSentence); assertEquals(emptyList<Needs>(), Draft("Dentist tomorrow 4 pm").needs())
        assertFalse(Draft("Dentist", date = day).isSentence); assertEquals(listOf(Needs.Time), Draft("Dentist", date = day).needs())
        assertEquals(listOf(Needs.Text), Draft(" ").needs())
        assertEquals(listOf(Needs.Date, Needs.Time), Draft("Dentist", reminders = emptyList()).needs())
        assertEquals(listOf(Needs.ShortName), base.copy(text = "a".repeat(81)).needs())
    }

    @Test
    fun `usual values are left out, none is said`() {
        assertEquals(json("""{"title":"Walk","time":"17:30","repeat":{"kind":"once","date":"2027-03-05"}}"""), base.newSchedule())
        assertEquals(
            json("""{"title":"Walk","time":"17:30","repeat":{"kind":"once","date":"2027-03-05"},"duration_minutes":null,"reminders_before":[]}"""),
            base.copy(lengthChosen = true, reminders = emptyList()).newSchedule(),
        )
    }

    @Test
    fun `every kind of repeat`() {
        assertEquals(json("""{"kind":"daily","interval":3}"""), repeat(RepeatDraft(RepeatKind.Daily, 3)))
        assertEquals(json("""{"kind":"weekly","weekdays":[1,4],"from":"2027-03-05","until":"2027-06-30"}"""),
            repeat(RepeatDraft(RepeatKind.Weekly, weekdays = setOf(4, 1), ends = Ends.On, until = LocalDate.of(2027, 6, 30)), day))
        assertEquals(json("""{"kind":"monthly","days":[10,31],"last_day":true,"short_months":"clamp","count":6}"""),
            repeat(RepeatDraft(RepeatKind.Monthly, days = setOf(31, 10), lastDay = true, shortMonths = "clamp", ends = Ends.After, count = 6)))
        assertEquals(json("""{"kind":"monthly","days":[],"ordinals":[{"nth":-1,"weekday":5}]}"""), repeat(RepeatDraft(RepeatKind.Monthly, nth = -1, nthWeekday = 5)))
        assertEquals(json("""{"kind":"yearly","short_months":"skip","from":"2028-02-29"}"""), repeat(RepeatDraft(RepeatKind.Yearly, shortMonths = "skip"), LocalDate.of(2028, 2, 29)))
        assertEquals(json("""{"kind":"lunar_monthly","tithi":11,"paksha":"both"}"""), repeat(RepeatDraft(RepeatKind.Lunar, tithi = 11, paksha = "both")))
        assertEquals(json("""{"kind":"lunar_yearly","tithi":15,"paksha":"shukla","month":"kartika","two_days":"first"}"""),
            repeat(RepeatDraft(RepeatKind.Lunar, tithi = 15, paksha = "shukla", month = "kartika", twoDays = "first")))
    }

    @Test
    fun `what a repeat needs`() {
        fun needs(one: RepeatDraft, date: LocalDate? = null) = one.needs(date)
        assertEquals(listOf(Needs.Weekday), needs(RepeatDraft(RepeatKind.Weekly)))
        assertEquals(listOf(Needs.MonthDay), needs(RepeatDraft(RepeatKind.Monthly)))
        assertEquals(listOf(Needs.ShortMonths), needs(RepeatDraft(RepeatKind.Monthly, days = setOf(29))))
        assertEquals(listOf(Needs.ShortMonths), needs(RepeatDraft(RepeatKind.Yearly), LocalDate.of(2028, 2, 29)))
        assertEquals(listOf(Needs.Paksha, Needs.Tithi), needs(RepeatDraft(RepeatKind.Lunar)))
        assertEquals(listOf(Needs.EndDate), needs(RepeatDraft(RepeatKind.Daily, ends = Ends.On)))
        assertEquals(listOf(Needs.EndAfterStart), needs(RepeatDraft(RepeatKind.Daily, ends = Ends.On, until = day.minusDays(1)), day))
    }

    private fun schedule(repeat: String) = Schedule(
        "w", 3, "Walk", ScheduleState.Active, ScheduleKind.Gregorian, "", day, LocalTime.of(17, 30), 40, listOf(15, 0), null, json(repeat),
    )

    @Test
    fun `a schedule fills the form, and only what differs is sent`() {
        val old = schedule("""{"kind":"weekly","weekdays":[1,3],"interval":2,"from":"2027-03-01","count":8}""").draft()!!
        assertEquals(RepeatDraft(RepeatKind.Weekly, 2, setOf(1, 3), ends = Ends.After, count = 8), old.repeat); assertEquals(LocalDate.of(2027, 3, 1), old.date)
        assertNull(old.changeOf(old, "w", 3))
        assertEquals(json("""{"schedule_id":"w","revision":3,"time":"18:00"}"""), old.copy(time = LocalTime.of(18, 0)).changeOf(old, "w", 3))
        assertEquals(json("""{"schedule_id":"w","revision":3,"duration_minutes":null,"reminders_before":[]}"""), old.copy(minutes = null, reminders = emptyList()).changeOf(old, "w", 3))
        assertEquals(json("""{"schedule_id":"w","revision":3,"repeat":{"kind":"weekly","weekdays":[1],"interval":2,"from":"2027-03-01","count":8}}"""),
            old.copy(repeat = old.repeat.copy(weekdays = setOf(1))).changeOf(old, "w", 3))
    }

    @Test
    fun `a rule that the form cannot show is not offered for a change`() {
        assertNull(schedule("""{"kind":"lunar_monthly","tithi":11,"paksha":"shukla"}""").draft())
        assertNull(schedule("""{"kind":"monthly","days":[3],"ordinals":[{"nth":2,"weekday":3}]}""").draft())
        assertNull(schedule("""{"kind":"daily"}""").copy(repeat = null).draft())
    }
}
