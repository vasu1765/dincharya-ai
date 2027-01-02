package app.dincharya.ui.change

import androidx.compose.foundation.layout.padding
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringArrayResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import app.dincharya.R
import app.dincharya.ui.components.ChoiceRows
import app.dincharya.ui.components.SecondLine
import app.dincharya.ui.components.SectionTitle
import app.dincharya.ui.components.words
import java.time.LocalDate

/** The names of the API for the lunar months, in the order of `lunar_months`. */
internal val LUNAR_MONTHS = listOf(
    "chaitra", "vaishakha", "jyeshtha", "ashadha", "shravana", "bhadrapada", "ashvina", "kartika", "margashirsha", "pausha", "magha", "phalguna",
)
private val PAKSHAS = listOf("shukla" to R.string.shukla, "krishna" to R.string.krishna, "both" to R.string.both_pakshas)
internal val TWO_DAYS = listOf(null to R.string.two_days_usual, "review" to R.string.two_days_review, "first" to R.string.two_days_first, "last" to R.string.two_days_last)
private val SHORT = listOf("clamp" to R.string.short_clamp, "skip" to R.string.short_skip)
private val NTH = listOf(1, 2, 3, 4, 5, -1)

/** The choices of "Repeats". [lunar]: false for a schedule that exists and is not lunar. */
@Composable
internal fun RepeatPage(draft: Draft, today: LocalDate, lunar: Boolean, asked: List<Needs>, onChange: (Draft) -> Unit) {
    val repeat = draft.repeat
    fun set(next: RepeatDraft) = onChange(draft.copy(repeat = next))
    val kinds = RepeatKind.entries.filter { lunar || it != RepeatKind.Lunar }
    ChoiceRows(
        listOf(R.string.repeat_no, R.string.repeat_daily, R.string.repeat_weekly, R.string.repeat_monthly, R.string.repeat_yearly, R.string.repeat_lunar)
            .take(kinds.size).map { stringResource(it) },
        kinds.indexOf(repeat.kind), { set(RepeatDraft(kinds[it])) },
    )
    when (repeat.kind) {
        RepeatKind.No, RepeatKind.Daily, RepeatKind.Yearly -> {}
        RepeatKind.Weekly -> {
            SectionTitle(stringResource(R.string.weekdays_title))
            WeekdayMarks(weekdays(short = true), weekdays(short = false), { it + 1 in repeat.weekdays }, { set(repeat.copy(weekdays = repeat.weekdays.toggle(it + 1))) })
            Missing(asked, Needs.Weekday)
        }
        RepeatKind.Monthly -> Monthly(repeat, asked, ::set)
        RepeatKind.Lunar -> Lunar(repeat, asked, ::set)
    }
    if (repeat.mayBeMissing(draft.date)) {
        SectionTitle(stringResource(R.string.short_months))
        ChoiceRows(SHORT.map { stringResource(it.second) }, SHORT.indexOfFirst { it.first == repeat.shortMonths }, { set(repeat.copy(shortMonths = SHORT[it].first)) })
        Missing(asked, Needs.ShortMonths)
    }
    if (repeat.kind != RepeatKind.No && repeat.kind != RepeatKind.Lunar) {
        SectionTitle(stringResource(R.string.how_often))
        StepRow(every(repeat), repeat.interval, 1..99) { set(repeat.copy(interval = it)) }
        End(draft, today, asked, ::set)
    }
}

@Composable
private fun Monthly(repeat: RepeatDraft, asked: List<Needs>, set: (RepeatDraft) -> Unit) {
    ChoiceRows(
        listOf(stringResource(R.string.by_day_number), stringResource(R.string.by_weekday)), if (repeat.nth == null) 0 else 1,
        { set(RepeatDraft(RepeatKind.Monthly, repeat.interval, nth = if (it == 0) null else 1)) }, Modifier.padding(top = 8.dp),
    )
    if (repeat.nth == null) {
        val days = (1..31).map { "$it" }
        MarkChips(days, days, { it + 1 in repeat.days }, { set(repeat.copy(days = repeat.days.toggle(it + 1))) })
        MarkRow(stringResource(R.string.last_day_of_month), repeat.lastDay) { set(repeat.copy(lastDay = it)) }
        Missing(asked, Needs.MonthDay)
    } else {
        SectionTitle(stringResource(R.string.which_week))
        val names = NTH.map { nth(it) }
        MarkChips(names, names, { NTH[it] == repeat.nth }, { set(repeat.copy(nth = NTH[it])) })
        WeekdayMarks(weekdays(short = true), weekdays(short = false), { it + 1 == repeat.nthWeekday }, { set(repeat.copy(nthWeekday = it + 1)) })
    }
}

@Composable
private fun Lunar(repeat: RepeatDraft, asked: List<Needs>, set: (RepeatDraft) -> Unit) {
    SectionTitle(stringResource(R.string.paksha))
    ChoiceRows(PAKSHAS.map { stringResource(it.second) }, PAKSHAS.indexOfFirst { it.first == repeat.paksha }, { set(repeat.copy(paksha = PAKSHAS[it].first)) })
    Missing(asked, Needs.Paksha)
    val months = stringArrayResource(R.array.lunar_months)
    SectionTitle(stringResource(R.string.pick_repeat))
    ChoiceRows(
        listOf(stringResource(R.string.lunar_every_month), stringResource(R.string.lunar_once_year)), if (repeat.month == null) 0 else 1,
        { set(repeat.copy(month = if (it == 0) null else repeat.month ?: LUNAR_MONTHS[0])) },
    )
    if (repeat.month != null) {
        SectionTitle(stringResource(R.string.lunar_month))
        MarkChips(months.toList(), months.toList(), { LUNAR_MONTHS[it] == repeat.month }, { set(repeat.copy(month = LUNAR_MONTHS[it])) })
    }
    SectionTitle(stringResource(R.string.tithi))
    Missing(asked, Needs.Tithi)
    ChoiceRows((1..15).map { "$it · ${tithiName(it, repeat.paksha)}" }, (repeat.tithi ?: 0) - 1, { set(repeat.copy(tithi = it + 1)) })
    SectionTitle(stringResource(R.string.two_days))
    ChoiceRows(TWO_DAYS.map { stringResource(it.second) }, TWO_DAYS.indexOfFirst { it.first == repeat.twoDays }, { set(repeat.copy(twoDays = TWO_DAYS[it].first)) })
    SecondLine(stringResource(R.string.lunar_note), Modifier.padding(16.dp, 12.dp))
}

/** Ekadashi; the 15th is called Purnima or Amavasya. */
@Composable
internal fun tithiName(number: Int, paksha: String?): String {
    val words = words()
    val shukla = words.tithi(number)
    val krishna = words.tithi(number + 15)
    return when {
        paksha == "shukla" -> shukla
        paksha == "krishna" -> krishna
        number == 15 -> "$shukla, $krishna"
        else -> shukla.substringAfter(' ')
    }
}

@Composable
private fun End(draft: Draft, today: LocalDate, asked: List<Needs>, set: (RepeatDraft) -> Unit) {
    val repeat = draft.repeat
    var opens by rememberSaveable { mutableStateOf(false) }
    SectionTitle(stringResource(R.string.ends))
    ChoiceRows(
        listOf(stringResource(R.string.ends_never), stringResource(R.string.ends_on), stringResource(R.string.ends_after)), repeat.ends.ordinal,
        { set(repeat.copy(ends = Ends.entries[it])) },
    )
    if (repeat.ends == Ends.On) PickRow(
        stringResource(R.string.last_date), repeat.until?.let { words().longDay(it) } ?: stringResource(R.string.not_chosen_yet), { opens = true },
        asked.find { it == Needs.EndDate || it == Needs.EndAfterStart }?.let { stringResource(it.sentence) },
    )
    if (repeat.ends == Ends.After) StepRow(stringResource(R.string.n_times, repeat.count), repeat.count, 1..999) { set(repeat.copy(count = it)) }
    if (opens) DateDialog(repeat.until, today, { opens = false }) { opens = false; set(repeat.copy(until = it)) }
}

@Composable
private fun Missing(asked: List<Needs>, one: Needs) {
    if (one in asked) MissingText(stringResource(one.sentence), Modifier.padding(16.dp, 4.dp))
}

@Composable
private fun every(repeat: RepeatDraft): String {
    val n = repeat.interval
    val (one, many) = when (repeat.kind) {
        RepeatKind.Weekly -> R.string.repeat_weekly to R.string.every_n_weeks
        RepeatKind.Monthly -> R.string.repeat_monthly to R.string.every_n_months
        RepeatKind.Yearly -> R.string.repeat_yearly to R.string.every_n_years
        else -> R.string.repeat_daily to R.string.every_n_days
    }
    return if (n == 1) stringResource(one) else stringResource(many, n)
}

@Composable
private fun nth(number: Int) = if (number == -1) stringResource(R.string.nth_last) else stringArrayResource(R.array.nth)[number - 1]

@Composable
private fun weekdays(short: Boolean) = stringArrayResource(if (short) R.array.weekdays_short else R.array.weekdays).toList()

private fun Set<Int>.toggle(one: Int) = if (one in this) this - one else this + one

/** The chosen repeat in one line of the form. */
@Composable
internal fun RepeatDraft.inWords(): String {
    val base = when (kind) {
        RepeatKind.No -> return stringResource(R.string.repeat_no)
        RepeatKind.Lunar -> {
            val name = tithi?.let { tithiName(it, paksha) } ?: return stringResource(R.string.repeat_lunar)
            return month?.let { stringResource(R.string.lunar_year_only, name, stringArrayResource(R.array.lunar_months)[LUNAR_MONTHS.indexOf(it)]) }
                ?: stringResource(R.string.lunar_month_only, name)
        }
        else -> every(this)
    }
    val words = words()
    val names = weekdays(short = true)
    val which = when {
        kind == RepeatKind.Weekly -> weekdays.sorted().joinToString(", ") { names[it - 1] }
        kind == RepeatKind.Monthly && nth != null -> stringResource(R.string.nth_weekday, nth(nth), weekdays(short = false)[nthWeekday - 1])
        kind == RepeatKind.Monthly -> (days.sorted().map { "$it" } + listOfNotNull(if (lastDay) stringResource(R.string.last_day_of_month) else null)).joinToString(", ")
        else -> ""
    }
    val end = when (ends) {
        Ends.Never -> ""
        Ends.On -> until?.let { stringResource(R.string.until_date, words.longDay(it)) } ?: ""
        Ends.After -> stringResource(R.string.n_times, count)
    }
    return listOf(base, which, end).filter { it.isNotEmpty() }.joinToString(", ")
}
