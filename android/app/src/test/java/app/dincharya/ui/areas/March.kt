package app.dincharya.ui.areas

import app.dincharya.core.IST
import app.dincharya.data.BillDue
import app.dincharya.data.Bills
import app.dincharya.data.Bot
import app.dincharya.data.Check
import app.dincharya.data.DatabaseState
import app.dincharya.data.FakeRepository
import app.dincharya.data.Goal
import app.dincharya.data.GoalState
import app.dincharya.data.Health
import app.dincharya.data.Language
import app.dincharya.data.Learning
import app.dincharya.data.LearningGoal
import app.dincharya.data.Loaded
import app.dincharya.data.LunarConvention
import app.dincharya.data.PaidBill
import app.dincharya.data.PaidBills
import app.dincharya.data.Parts
import app.dincharya.data.PlanState
import app.dincharya.data.Reflection
import app.dincharya.data.ReminderHealth
import app.dincharya.data.Repository
import app.dincharya.data.Resource
import app.dincharya.data.Routine
import app.dincharya.data.RoutineCount
import app.dincharya.data.RoutineDay
import app.dincharya.data.RoutineWeek
import app.dincharya.data.Routines
import app.dincharya.data.SavedSettings
import app.dincharya.data.StudyReport
import app.dincharya.data.StudyResult
import app.dincharya.data.Today
import app.dincharya.data.TodayBills
import app.dincharya.data.TodayLearning
import app.dincharya.data.TodayReflection
import app.dincharya.data.TodayRoutines
import app.dincharya.data.Topic
import app.dincharya.data.TopicState
import java.time.Clock
import java.time.LocalDate
import java.time.LocalTime
import java.time.OffsetDateTime
import kotlinx.coroutines.flow.flowOf

/** The invented data of docs/engineering/m11/screens.html: Thursday, 4 March 2027, 12:10 PM. */
internal object March : Repository by FakeRepository() {
    val today: LocalDate = LocalDate.of(2027, 3, 4)
    private fun at(date: LocalDate, hour: Int, minute: Int): OffsetDateTime = date.atTime(hour, minute).atZone(IST).toOffsetDateTime()
    private val now = at(today, 12, 10)
    val clock: Clock = Clock.fixed(now.toInstant(), IST)
    private fun <T> answer(data: T) = flowOf(Loaded(data, now))

    private val statistics = Goal(
        "1", "Statistics", GoalState.Active, LocalDate.of(2027, 6, 30), null, 310, 3, 8, "Sampling", at(today, 19, 0), PlanState.Active, 1,
    )
    private val topics = listOf(
        "Describing data" to 12, "Probability rules" to 3, "Random variables" to 18, "Sampling" to null, "Confidence intervals" to null,
        "Hypothesis tests" to null, "Regression" to null, "Experiments" to null,
    ).mapIndexed { i, (title, revise) ->
        val state = if (i < 3) TopicState.Done else if (i == 3) TopicState.InProgress else TopicState.Pending
        Topic("$i", i + 1, title, state, if (i == 0) 8 else null, if (i == 0) 10 else null, revise?.let { LocalDate.of(2027, 3, it) })
    }
    override fun learning() = answer(
        Learning(true, listOf(statistics, Goal("2", "Sanskrit reading", GoalState.Active, null, null, 90, 2, 5, null, null, PlanState.Paused, 0))),
    )
    override fun learningGoal(id: String) = answer(
        LearningGoal(
            true, statistics, topics,
            listOf(Resource("3", "link", "Sampling, with examples", "https://example.org/sampling"), Resource("3", "book", "Statistics, chapter 4", null)),
            listOf(StudyReport(today.minusDays(1), "Sampling", StudyResult.Partial, 45, null, null), StudyReport(today.minusDays(4), "Describing data", StudyResult.QuizResult, null, 8, 10)),
        ),
    )

    private fun week(id: String, name: String, goal: Int, monday: LocalDate, minutes: Int, marks: String): RoutineCount {
        val days = marks.mapIndexed { i, mark -> RoutineDay(monday.plusDays(i.toLong()), mark != '.', mark == 'x') }
        return RoutineCount(id, name, goal, days.count { it.marked }, minutes, days.filter { it.planned && !it.marked && it.date < today }.map { it.date }, days)
    }
    private val monday = today.minusDays(3)
    private val weeks = listOf(
        RoutineWeek(monday, listOf(week("1", "Yoga", 5, monday, 70, "xxoxooo"), week("2", "Walk", 4, monday, 0, "x.xo.o."))),
        RoutineWeek(monday.minusWeeks(1), listOf(week("1", "Yoga", 5, monday.minusWeeks(1), 200, "xxx.xx."), week("2", "Walk", 4, monday.minusWeeks(1), 0, "x.xo.x."))),
    )
    override fun routines() = answer(Routines(true, weeks))
    override fun routine(id: String) = answer(
        Routine(
            true, weeks.map { week -> week.copy(items = week.items.filter { it.id == id }) },
            if (id == "1") listOf("Surya Namaskar, 6 rounds", "Standing poses", "Shavasana, 5 min") else emptyList(),
        ),
    )

    private val rent = BillDue("1", "Rent", "1", at(today.minusDays(3), 9, 0))
    private val coming = listOf(BillDue("2", "Internet", "2", at(today.plusDays(1), 9, 0)), BillDue("3", "Electricity", "3", at(today.plusDays(6), 9, 0)))
    private val paid = listOf(PaidBill("3", "Electricity", 2, 314_000), PaidBill("2", "Internet", 2, 199_800), PaidBill("1", "Rent", 2, 3_600_000))
    override fun bills(year: Int?) = answer(Bills(true, listOf(rent), coming, PaidBills(2027, paid, 4_113_800)))

    override fun reflection() = answer(
        Reflection(LocalTime.of(21, 30), listOf("What went well today?", "What did I put off, and why?", "Whom do I want to thank?"), 4, 1),
    )

    override fun today() = answer(
        Today(
            today, emptyList(), false, null, TodayRoutines(true, monday, weeks[0].items), TodayBills(true, listOf(rent), coming),
            TodayLearning(true, emptyList(), 1), TodayReflection(LocalTime.of(21, 30), 3, 4, 1),
        ),
    )

    override fun health() = answer(
        Health(
            "1.0", "example", DatabaseState.Ok, Bot(true, true), ReminderHealth(3, 0, 0, 0, 0, 0, emptyList()), at(today, 3, 5),
            Check(at(today.minusDays(4), 3, 40), at(today.minusDays(4), 3, 40)), null, at(today.plusDays(16), 12, 0),
        ),
    )
    override fun settings() = answer(
        SavedSettings(
            Language.En, "New Delhi", "Asia/Kolkata", LunarConvention.Purnimanta, null, listOf(0, 15), null, LocalTime.of(7, 0),
            Parts(learning = true, routines = true, bills = true, reflection = false), emptyList(),
        ),
    )
}
