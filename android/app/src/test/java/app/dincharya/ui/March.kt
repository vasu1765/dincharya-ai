package app.dincharya.ui

import app.dincharya.core.IST
import app.dincharya.core.now
import app.dincharya.data.Agenda
import app.dincharya.data.AppData
import app.dincharya.data.Appearance
import app.dincharya.data.Appointment
import app.dincharya.data.BillDue
import app.dincharya.data.Exchange
import app.dincharya.data.FakeConnections
import app.dincharya.data.FakePhoneChoices
import app.dincharya.data.FakeRepository
import app.dincharya.data.Health
import app.dincharya.data.Language
import app.dincharya.data.Loaded
import app.dincharya.data.LunarMonth
import app.dincharya.data.LunarMonths
import app.dincharya.data.NextTopic
import app.dincharya.data.Paksha
import app.dincharya.data.PanchangDay
import app.dincharya.data.Problem
import app.dincharya.data.Reminder
import app.dincharya.data.ReminderState
import app.dincharya.data.Reply
import app.dincharya.data.ReplyKind
import app.dincharya.data.Repository
import app.dincharya.data.RoutineCount
import app.dincharya.data.Schedule
import app.dincharya.data.ScheduleKind
import app.dincharya.data.ScheduleState
import app.dincharya.data.Schedules
import app.dincharya.data.Sky
import app.dincharya.data.TithiChange
import app.dincharya.data.Today
import app.dincharya.data.TodayBills
import app.dincharya.data.TodayLearning
import app.dincharya.data.TodayReflection
import app.dincharya.data.TodayRoutines
import java.time.Clock
import java.time.LocalDate
import java.time.LocalTime
import java.time.OffsetDateTime
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.flow.flowOf
import kotlinx.coroutines.runBlocking

private val day = LocalDate.of(2027, 3, 4)
private fun at(date: LocalDate, hour: Int, minute: Int = 0): OffsetDateTime = date.atTime(hour, minute).atZone(IST).toOffsetDateTime()

/** The invented Thursday of docs/engineering/m11/screens.html behind the real screens. [offline]: 3:25 PM, saved at 8:10 AM. */
class March(private val offline: Boolean = false, private val billsOff: Boolean = false, private val language: Language = Language.En) :
    Repository by FakeRepository() {
    val clock: Clock = Clock.fixed((if (offline) at(day, 15, 25) else at(day, 12, 10)).toInstant(), IST)
    private val examples = FakeRepository()

    private fun <T> give(data: T): Flow<Loaded<T>> = flowOf(
        if (offline) Loaded(data, at(day, 8, 10), saved = true, problem = Problem.NotReachable) else Loaded(data, at(day, 12, 10)),
    )
    private fun <T> Flow<Loaded<T>>.data(): T = runBlocking { first().data!! }

    private fun entry(rule: String, date: LocalDate, from: LocalTime, minutes: Int?) = at(date, from.hour, from.minute).let { start ->
        Appointment(
            "$rule $date", rule, rule, rule == "Puja", start, minutes?.let { start.plusMinutes(it.toLong()) }, minutes, false, false,
            listOf(Reminder(0, start, if (start < clock.now()) ReminderState.Sent else ReminderState.Planned)),
        )
    }

    private val all = (0L..41L).map { LocalDate.of(2027, 2, 22).plusDays(it) }.flatMap { date ->
        val weekday = date.dayOfWeek.value
        listOfNotNull(
            entry("Yoga", date, LocalTime.of(6, 0), 45),
            if (date == LocalDate.of(2027, 3, 18)) entry("Puja", date, LocalTime.of(6, 30), null) else null,
            if (date.dayOfMonth == 10) entry("Pay the electricity bill", date, LocalTime.of(9, 0), null) else null,
            if (date == day) entry("Team call", date, LocalTime.of(9, 30), 30) else null,
            if (date == day) entry("Call the plumber", date, LocalTime.of(13, 0), null) else null,
            if (date == day.plusDays(1)) entry("Pay the internet bill", date, LocalTime.of(11, 0), null) else null,
            if (date == day.plusDays(1)) entry("Dentist", date, LocalTime.of(16, 0), 30) else null,
            if (weekday in setOf(1, 3, 4, 6)) entry("Walk", date, LocalTime.of(17, 30), 40) else null,
            if (weekday in setOf(2, 4)) entry("Study: Statistics", date, LocalTime.of(19, 0), 45) else null,
        )
    }

    private val sky = examples.panchangDay(day).data().copy(
        changes = listOf(TithiChange(at(day, 7, 26), 27, Paksha.Krishna, "Krishna Dwadashi")),
        month = LunarMonths(LunarMonth("Phalguna", false), LunarMonth("Magha", false)),
    )

    override fun today() = give(Today(
        day, all.filter { it.starts.toLocalDate() == day }, false, Sky(sky.sunrise, sky.sunset, sky.tithiAtSunrise, sky.changes),
        TodayRoutines(true, LocalDate.of(2027, 3, 1), listOf(
            RoutineCount("r1", "Yoga", 5, 3, 70, emptyList(), emptyList()), RoutineCount("r2", "Walk", 4, 2, 0, emptyList(), emptyList()),
        )),
        if (billsOff) TodayBills(false, emptyList(), emptyList()) else TodayBills(
            true, listOf(BillDue("b1", "Rent", "o1", at(LocalDate.of(2027, 3, 1), 9))),
            listOf(BillDue("b2", "Internet", "Pay the internet bill 2027-03-05", at(day.plusDays(1), 11))),
        ),
        TodayLearning(true, listOf(NextTopic("g1", "Statistics", "t4", "Sampling")), 1),
        TodayReflection(LocalTime.of(21, 30), 3, 4, 1),
    ))

    override fun agenda(from: LocalDate, to: LocalDate) =
        give(Agenda(from, to, all.filter { it.starts.toLocalDate() in from..to }, false, LocalDate.of(2028, 4, 7)))

    override fun panchangDay(date: LocalDate): Flow<Loaded<PanchangDay>> = if (date == day) give(sky) else examples.panchangDay(date)
    override fun panchangMonth(month: java.time.YearMonth) = examples.panchangMonth(month)
    override fun settings() = give(examples.settings().data().let { it.copy(language = language, parts = it.parts.copy(bills = !billsOff)) })
    override fun health(): Flow<Loaded<Health>> = give(examples.health().data().let { it.copy(reminders = it.reminders!!.copy(unconfirmed = 0), approvalEnds = at(LocalDate.of(2027, 3, 20), 12)) })

    private fun rule(title: String, kind: ScheduleKind, repeat: String, time: LocalTime, minutes: Int?, before: List<Int>, next: LocalDate) =
        Schedule(title, 1, title, ScheduleState.Active, kind, repeat, day, time, minutes, before, at(next, time.hour, time.minute))

    override fun schedules() = give(Schedules(listOf(
        rule("Yoga", ScheduleKind.Daily, "Every day at 6:00 AM", LocalTime.of(6, 0), 45, listOf(0), day.plusDays(1)),
        rule("Walk", ScheduleKind.Gregorian, "Every Mon, Wed, Thu and Sat at 5:30 PM", LocalTime.of(17, 30), 40, listOf(0, 15), day),
        rule("Study: Statistics", ScheduleKind.Gregorian, "Every Tue and Thu at 7:00 PM", LocalTime.of(19, 0), 45, listOf(0), day),
        rule("Dentist", ScheduleKind.Once, "Fri, 5 Mar 2027 at 4:00 PM", LocalTime.of(16, 0), 30, listOf(60), day.plusDays(1)),
        rule("Pay the electricity bill", ScheduleKind.Gregorian, "Every month on the 10th at 9:00 AM", LocalTime.of(9, 0), null, listOf(1440), day.plusDays(6)),
        rule("Puja", ScheduleKind.Lunar, "Every Shukla Ekadashi at 6:30 AM", LocalTime.of(6, 30), null, listOf(30), day.plusDays(14)),
        Schedule("Piano", 1, "Piano", ScheduleState.Paused, null, null, null, null, null, null, null),
    ), false))

    private fun said(number: Long, minute: Int, question: String, kind: ReplyKind, text: String, link: String? = null) =
        Exchange(number, at(day, 12, minute), question, Reply(kind, text, link, Language.En, emptyList(), null))

    override val conversation = MutableStateFlow(if (offline) emptyList() else listOf(
        said(1, 4, "What do I have tomorrow?", ReplyKind.Answer,
            "Tomorrow, Fri, 5 Mar 2027 (IST)\n6:00 AM to 6:45 AM · Yoga\n11:00 AM · Pay the internet bill\n4:00 PM to 4:30 PM · Dentist", "calendar/day/2027-03-05"),
        said(2, 6, "When is the next Shukla Ekadashi?", ReplyKind.Answer,
            "Shukla Ekadashi: Thu, 18 Mar 2027, in 14 days.\nDates are the Tithi at sunrise in Delhi. The day of a fast can differ by tradition.", "calendar/day/2027-03-18"),
        said(3, 9, "Move Dentist tomorrow to 5 PM", ReplyKind.Change, "Move Dentist tomorrow to 5 PM"),
    ))

    fun app(appearance: Appearance = Appearance.Light) = AppData(this, FakeConnections(), FakePhoneChoices(appearance, language = language), clock)
}
