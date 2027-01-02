package app.dincharya.ui.components

import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.Density
import androidx.compose.ui.unit.dp
import app.dincharya.R
import app.dincharya.ui.Language
import app.dincharya.ui.Place
import java.time.LocalDate
import java.time.YearMonth

/** The invented data of docs/engineering/m11/screens.html, put together from the components only. */
internal object Samples {
    val today: LocalDate = LocalDate.of(2027, 3, 4)
    val now = today.atTime(12, 10)!!
    val sun = SunTimes(java.time.LocalTime.of(6, 44), java.time.LocalTime.of(18, 23))
    private fun event(title: String, h: Int, m: Int, toH: Int? = null, toM: Int = 0, detail: String? = null) =
        DayEvent(title, title, today.atTime(h, m), toH?.let { today.atTime(it, toM) }, detail)
    val events = listOf(
        event("Yoga", 6, 0, 6, 45), event("Team call", 9, 30, 10), event("Call the plumber", 13, 0),
        event("Walk", 17, 30, 18, 10), event("Study: Statistics", 19, 0, 19, 45, "next topic Sampling"),
    )

    @Composable
    fun Today(offline: Boolean = false, onEvent: (DayEvent) -> Unit = {}) {
        val present = if (offline) today.atTime(15, 25) else now
        val status = DataStatus(offlineAsOf = if (offline) today.atTime(8, 10) else null)
        Screen(
            { DateHeader(words().day(today), subtitle = words().weekday(today)) { ConnectionButton(if (offline) Cloud.Offline else Cloud.Connected, now, today, {}) } },
            ScreenState.Ready(Unit, status), today, {}, {},
        ) {
            LazyColumn {
                item { TithiRow(26, listOf("Krishna Dwadashi from 7:26 AM")) }
                dayList(today, events, sun, present, onEvent, earlierOpen = false)
                item {
                    PartRow(Part.Learning, listOf("1 topic due for revision"), {}); RowDivider()
                    PartRow(Part.Routines, listOf("This week: Yoga 3 of 5 · Walk 2 of 4"), {}); RowDivider()
                    if (!offline) { PartRow(Part.Bills, listOf("Rent open since 1 Mar", "Internet due tomorrow"), {}); RowDivider() }
                    PartRow(Part.Reflection, listOf("Question at 9:30 PM"), {})
                }
            }
        }
    }

    /** The highlighted row: soon, running, and on another day. */
    @Composable
    fun Next() = Column {
        NextRow(events[2], today.atTime(12, 20), {})
        NextRow(events[4], today.atTime(19, 5), {})
        NextRow(events[0].copy(start = today.plusDays(2).atTime(6, 0), end = null), now, {})
    }

    /** The bar on three widths with three sizes of text, each with its first, a middle and its last entry chosen. */
    @Composable
    fun Bars() = Column {
        for (width in listOf(320, 360, 412)) for (text in listOf(1f, 1.3f, 2f))
            CompositionLocalProvider(LocalDensity provides Density(LocalDensity.current.density, text)) {
                for (place in listOf(Place.Today, Place.Assistant, Place.Settings)) Box(Modifier.width(width.dp).padding(bottom = 4.dp)) { MainBar(place, {}) }
            }
    }

    @Composable
    fun Day() = Screen(
        { DateHeader(words().day(today), subtitle = words().weekday(today), onTitle = {}) { Arrows("before", {}, "after", {}) } },
        ScreenState.Ready(Unit), today, {}, {},
    ) {
        LazyColumn {
            item { ViewSwitch(calendarViews(), 0, {}); AllSchedulesRow({}) }
            item { TithiRow(26, listOf(words().tithi(27) + " 7:26 AM", "New Delhi"), moon = 48.dp) }
            dayList(today, events, sun, now, {})
        }
    }

    private val tithis = listOf(24, 25, 26, 26) + (27..30) + (1..23) + 24
    @Composable
    fun Month(onDay: (LocalDate) -> Unit = {}) = Screen(
        { DateHeader(words().month(YearMonth.of(2027, 3))) { Arrows("before", {}, "after", {}) } },
        ScreenState.Ready(Unit, DataStatus(loading = true)), today, {}, {},
    ) {
        Column(Modifier.verticalScroll(rememberScrollState())) {
            ViewSwitch(calendarViews(), 2, {})
            AllSchedulesRow({})
            val first = today.withDayOfMonth(1)
            val days = (0L..30L).map { first.plusDays(it) }.associateWith { MonthDate(it, tithis[it.dayOfMonth - 1], if (it.dayOfMonth == 30) null else it.dayOfMonth % 5, if (it.dayOfMonth == 6) "Maha Shivaratri" else null) }
            MonthGrid(YearMonth.of(2027, 3), days + (today.withDayOfMonth(31) to MonthDate(today.withDayOfMonth(31), null, 1)), today, onDay)
            SectionTitle("Lunar dates and festivals")
            LunarDateRow(listOf(today.minusDays(1), today), 26, words().tithi(26))
            LunarDateRow(listOf(today.plusDays(2)), 28, "Maha Shivaratri", note = "checked date for Delhi", festival = true)
            LunarDateRow(listOf(today.plusDays(4)), 30, words().tithi(30), onClick = {})
            LunarDateRow(listOf(today.plusDays(18)), 15, words().tithi(15))
        }
    }

    private fun week(vararg marks: DayMark) = marks.mapIndexed { i, mark -> today.minusDays(3L - i) to mark }

    @Composable
    fun Routines() = Column(Modifier.verticalScroll(rememberScrollState())) {
        PartTopBar(stringResource(R.string.routines), part = Part.Routines, onBack = {})
        SectionTitle("This week · Mon 1 to Sun 7 Mar")
        val (m, n, p, o) = listOf(DayMark.Marked, DayMark.NotMarked, DayMark.Planned, DayMark.Nothing)
        RoutineBlock("Yoga", 5, 3, week(m, m, n, m, p, p, p), 70, steps = listOf("Surya Namaskar, 6 rounds", "Standing poses", "Shavasana, 5 min"))
        RowDivider()
        RoutineBlock("Walk", 4, 2, week(m, o, m, p, o, p, o), 0, onClick = {})
        MarksKey()
        SectionTitle("Last week · 22 to 28 Feb")
        FactRow("Yoga", "5 of 5 days · 3 h 20 min")
    }

    @Composable
    fun LearningAndBills(hidden: Boolean = true) = Column(Modifier.verticalScroll(rememberScrollState())) {
        PartTopBar(stringResource(R.string.learning), part = Part.Learning, onBack = {})
        GoalBlock("Statistics", LocalDate.of(2027, 6, 30), 3, 8, 310) {
            FactRow("Next session", "Today, 7:00 PM")
            FactRow("Next topic", "Sampling")
        }
        TopicRow(1, "Describing data", TopicState.Done, score = "quiz 8 of 10", reviseOn = today.plusDays(8))
        TopicRow(4, "Sampling", TopicState.InProgress)
        TopicRow(5, "Confidence intervals", TopicState.Pending)
        LinkRow("All 8 topics", {})
        RowDivider()
        GoalBlock("Sanskrit reading", null, 2, 5, 0, folded = true, note = "plan paused", onClick = {})
        PartTopBar(stringResource(R.string.bills), part = Part.Bills, onBack = {})
        SectionTitle("Open")
        DueRow("Rent", today.minusDays(3), today)
        SectionTitle("Coming")
        DueRow("Internet", today.plusDays(1), today)
        DueRow("Electricity", today.plusDays(6), today)
        YearRow("Paid in 2027", {}, null)
        PaidRow("Electricity", 2, 314_000, hidden)
        PaidRow("Rent", 2, 12_400_050, false)
        TelegramHint("The year is the year of payment. Done on a reminder does not mean paid.")
        PartTopBar(stringResource(R.string.reflection), part = Part.Reflection, onBack = {})
        SectionTitle("Last 7 days")
        CountPair(4, 1)
        QuestionRow(1, "What went well today?")
    }

    private val noActions = AnswerActions({}, {})
    val exchanges = listOf(
        Exchange("1", today.atTime(12, 4), "What do I have tomorrow?", listOf(
            TextBlock("Tomorrow, Fri, 5 Mar 2027 (IST)\n6:00 AM to 6:45 AM · Yoga\n11:00 AM · Pay the internet bill, ₹999", Language.English),
            LinkBlock("Open 5 March", "calendar/day/2027-03-05"),
        )),
        Exchange("2", today.atTime(12, 6), "Kal", listOf(
            TextBlock("Which day do you mean?", Language.English),
            ChoicesBlock(listOf(Choice("Yesterday", "What did I have yesterday?"), Choice("Tomorrow", "What do I have tomorrow?"))),
        )),
        Exchange("3", today.atTime(12, 9), "Move Dentist tomorrow to 5 PM", listOf(CopyBlock("Move Dentist tomorrow to 5 PM"))),
    )

    @Composable
    fun Assistant(actions: AnswerActions = noActions) = Column {
        PartTopBar(stringResource(R.string.assistant))
        Conversation(exchanges, today, true, actions, {}) { AskField("", {}, {}) }
    }

    @Composable
    fun AssistantOffline() = Column {
        PartTopBar(stringResource(R.string.assistant))
        StaleBanner(today.atTime(8, 10), today)
        Conversation(emptyList(), today, false, noActions, {}, empty = {
            ExampleChips(listOf("What do I have today?", "What is the Tithi today?", "Which festivals are coming?"), {})
        }) { AskField("Which bills are open?", {}, {}, onRetry = {}) }
    }

    @Composable
    fun States() = Column(Modifier.verticalScroll(rememberScrollState())) {
        NoticeLine("2 reminders may not have arrived", {})
        ErrorLine(stringResource(R.string.unreadable), {})
        PanchangMissing()
        TithiRow(null, listOf("New Delhi"))
        EmptyText("No routines yet.", example = "Track yoga, 5 times a week")
        for (state in listOf(ScreenState.NotSaved(), ScreenState.NoToken))
            Box(Modifier.height(220.dp * LocalDensity.current.fontScale)) { Screen({}, state, today, {}, {}) { _: Unit -> } }
        PartOff(Part.Bills)
        WeekDayRow(today, 26, today, false, {})
        EventRow(events[3], {})
        WeekDayRow(today.plusDays(1), 27, today, true, {})
        ScheduleRow("Walk", listOf("Every Mon, Wed, Thu and Sat at 5:30 PM", "Next today · 15 min before, at start"), {})
    }
}
