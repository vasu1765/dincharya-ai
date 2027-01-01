package app.dincharya.ui.components

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material3.LocalTextStyle
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.SegmentedButton
import androidx.compose.material3.SegmentedButtonDefaults
import androidx.compose.material3.SingleChoiceSegmentedButtonRow
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.rotate
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.rememberTextMeasurer
import androidx.compose.ui.unit.Density
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import app.dincharya.R
import app.dincharya.ui.LocalLanguage
import app.dincharya.ui.inVoice
import java.time.LocalDate
import java.time.YearMonth

/** Day, Week, Month; from M15 on also Bills, Ledger, Invoices. */
@Composable
fun ViewSwitch(options: List<String>, selected: Int, onSelect: (Int) -> Unit, modifier: Modifier = Modifier) =
    SingleChoiceSegmentedButtonRow(modifier.fillMaxWidth().padding(start = 16.dp, end = 16.dp, bottom = 8.dp)) {
        val scheme = MaterialTheme.colorScheme
        options.forEachIndexed { index, option ->
            SegmentedButton(
                selected = index == selected,
                onClick = { onSelect(index) },
                shape = SegmentedButtonDefaults.itemShape(index, options.size, MaterialTheme.shapes.medium),
                modifier = Modifier.heightIn(min = 48.dp),
                colors = SegmentedButtonDefaults.colors(
                    activeContainerColor = scheme.primaryContainer, activeContentColor = scheme.onPrimaryContainer,
                    activeBorderColor = scheme.outline, inactiveContainerColor = scheme.surface,
                    inactiveContentColor = scheme.onSurface, inactiveBorderColor = scheme.outline,
                ),
                contentPadding = PaddingValues(4.dp, 8.dp),               // room for the words at 200 % on a narrow phone
                icon = {},
            ) { AppText(option, style = MaterialTheme.typography.labelLarge, maxLines = 1) }
        }
    }

/** The words Day, Week and Month in the order of `CalendarView`. */
@Composable
fun calendarViews() = listOf(stringResource(R.string.view_day), stringResource(R.string.view_week), stringResource(R.string.view_month))

/** Under the switch, at the same place in all three views. */
@Composable
fun AllSchedulesRow(onClick: () -> Unit, modifier: Modifier = Modifier) = Row(
    modifier.fillMaxWidth().clickable(onClick = onClick).heightIn(min = 48.dp).padding(horizontal = 16.dp),
    verticalAlignment = Alignment.CenterVertically,
) {
    val color = MaterialTheme.colorScheme.primary
    AppIcon(R.drawable.event_repeat, tint = color)
    Spacer(Modifier.width(12.dp))
    AppText(stringResource(R.string.all_schedules), Modifier.weight(1f), MaterialTheme.typography.titleMedium, color)
    AppIcon(R.drawable.chevron_right, tint = color)
}

/**
 * One date of the grid. [tithi] at sunrise, null while it is unknown or uncertain: then there is no sign.
 * [entries] is null while it was not read yet: that is not the same as none.
 * [festival] is its name: the grid shows a diamond, TalkBack reads the name, and a [LunarDateRow] below shows it.
 */
data class MonthDate(val date: LocalDate, val tithi: Int?, val entries: Int?, val festival: String? = null)

/** A diamond: another shape than the dots of the entries. */
@Composable
private fun FestivalSign(color: Color, modifier: Modifier = Modifier) =
    Box(modifier.size(10.dp), Alignment.Center) { Box(Modifier.size(7.dp).rotate(45f).background(color)) }

internal val weekdayStyle @Composable get() = MaterialTheme.typography.labelMedium.copy(fontWeight = FontWeight.Normal)

/** How far the short names of the weekdays may grow, so that the longest ("Mangal") fits its [place]. */
@Composable
internal fun weekdayScale(place: Dp): Float {
    val words = words()
    val voice = LocalLanguage.current
    val one = Density(LocalDensity.current.density, 1f)
    val style = LocalTextStyle.current.merge(weekdayStyle)
    val measurer = rememberTextMeasurer()
    val monday = LocalDate.of(2027, 3, 1)
    val widest = (0L..6L).maxOf { measurer.measure(words.shortWeekday(monday.plusDays(it)).inVoice(voice), style, density = one).size.width }
    return (with(one) { (place - 2.dp).toPx() } / widest).coerceAtMost(1.5f)
}

/**
 * The month from Monday. A date that is not in [days] yet is shown without signs and dots.
 * On a narrow phone the grid takes the whole width, so that a date is as wide as possible.
 */
@Composable
fun MonthGrid(
    month: YearMonth,
    days: Map<LocalDate, MonthDate>,
    today: LocalDate,
    onDay: (LocalDate) -> Unit,
    modifier: Modifier = Modifier,
) = BoxWithConstraints(modifier.fillMaxWidth()) {
    val side = ((maxWidth - 48.dp * 7) / 2).coerceIn(0.dp, 12.dp)
    val scale = weekdayScale((maxWidth - side * 2) / 7)
    Column(Modifier.padding(horizontal = side)) { Weeks(month, days, today, onDay, scale) }
}

@Composable
private fun Weeks(month: YearMonth, days: Map<LocalDate, MonthDate>, today: LocalDate, onDay: (LocalDate) -> Unit, scale: Float) {
    val monday = month.atDay(1).let { it.minusDays(it.dayOfWeek.value - 1L) }
    val words = words()
    TextAtMost(scale) {
        Row(Modifier.clearAndSetSemantics {}) {                       // each day says its weekday itself
            for (i in 0L..6L) AppText(
                words.shortWeekday(monday.plusDays(i)), Modifier.weight(1f), weekdayStyle,
                MaterialTheme.colorScheme.onSurfaceVariant, androidx.compose.ui.text.style.TextAlign.Center, maxLines = 1,
            )
        }
    }
    val weeks = generateSequence(monday) { it.plusWeeks(1) }.takeWhile { it <= month.atEndOfMonth() }
    for (first in weeks) Row {
        for (i in 0L..6L) {
            val date = first.plusDays(i)
            if (YearMonth.from(date) != month) Spacer(Modifier.weight(1f))
            else MonthDay(days[date] ?: MonthDate(date, null, null), today, { onDay(date) }, Modifier.weight(1f))
        }
    }
}

/** Date, sign of the Tithi, diamond of a festival, up to three dots. The date grows to 150 %. Today has an edge as well as a colour. */
@Composable
fun MonthDay(day: MonthDate, today: LocalDate, onClick: () -> Unit, modifier: Modifier = Modifier) {
    val scheme = MaterialTheme.colorScheme
    val words = words()
    val isToday = day.date == today
    val ink = if (isToday) scheme.onPrimaryContainer else scheme.onSurface
    Column(
        modifier.clip(MaterialTheme.shapes.medium)
            .then(if (isToday) Modifier.background(scheme.primaryContainer).border(1.5.dp, scheme.primary, MaterialTheme.shapes.medium) else Modifier)
            .clickable(onClick = onClick).heightIn(min = 64.dp).padding(top = 4.dp, bottom = 6.dp)
            .sentence(
                "${words.weekday(day.date)} ${words.day(day.date)}",
                if (isToday) stringResource(R.string.day_today) else null,
                day.tithi?.let(words::tithi),
                when (day.entries) {
                    null -> null
                    0 -> stringResource(R.string.date_without_appointments)
                    else -> pluralStringResource(R.plurals.appointments, day.entries, day.entries)
                },
                day.festival,
            ),
        horizontalAlignment = Alignment.CenterHorizontally,
    ) {
        TextAtMost(1.5f) {
            AppText(
                day.date.dayOfMonth.toString(),
                style = MaterialTheme.typography.titleMedium.copy(fontWeight = if (isToday) FontWeight.SemiBold else FontWeight.Medium),
                color = if (day.date < today) scheme.onSurfaceVariant else ink,
            )
        }
        Box(Modifier.height(16.dp), Alignment.Center) {
            if (day.tithi != null) MoonDisc(day.tithi)
            if (day.festival != null) FestivalSign(ink, Modifier.offset(x = 15.dp))
        }
        Row(Modifier.padding(top = 5.dp), Arrangement.spacedBy(3.dp)) {
            repeat(minOf(day.entries ?: 0, 3)) { Box(Modifier.size(5.dp).background(scheme.primary, CircleShape)) }
        }
    }
}

/** Ekadashi, Purnima, Amavasya or a festival under the month. A Tithi at two sunrises has both [dates]. [festival] adds the sign of the grid. */
@Composable
fun LunarDateRow(
    dates: List<LocalDate>,
    tithi: Int?,
    title: String,
    modifier: Modifier = Modifier,
    note: String? = if (dates.size > 1) stringResource(R.string.two_sunrises) else null,
    festival: Boolean = false,
    onClick: (() -> Unit)? = null,
) {
    val words = words()
    val date = dates.dropLast(1).joinToString("") { "${it.dayOfMonth}, " } + words.shortDay(dates.last())
    val frame = modifier.fillMaxWidth()
        .then(if (onClick == null) Modifier else Modifier.clickable(onClick = onClick).heightIn(min = 48.dp))
        .padding(16.dp, 6.dp).semantics(mergeDescendants = true) {}
    val style = MaterialTheme.typography.bodyMedium.copy(fontWeight = FontWeight.Medium, lineHeight = MaterialTheme.typography.titleMedium.lineHeight)
    val quiet = MaterialTheme.colorScheme.onSurfaceVariant
    val body = @Composable {
        Row {
            // in the middle of the first line, whatever the size of the text
            val line = with(LocalDensity.current) { MaterialTheme.typography.titleMedium.lineHeight.toDp() }
            if (tithi != null) MoonDisc(tithi, Modifier.padding(top = (line - 20.dp).coerceAtLeast(0.dp) / 2 + 1.dp), 20.dp) else Spacer(Modifier.size(20.dp))
            Spacer(Modifier.width(12.dp))
            Column {
                Row {
                    AppText(title, Modifier.weight(1f, fill = false), MaterialTheme.typography.titleMedium)
                    if (festival) FestivalSign(MaterialTheme.colorScheme.onSurface, Modifier.padding(start = 8.dp, top = (line - 10.dp) / 2 + 1.dp))
                }
                if (note != null) SecondLine(note)
            }
        }
    }
    if (largeText) Column(frame) { AppText(date, style = style, color = quiet); body() }
    else Row(frame) { 
        AppText(date, Modifier.widthIn(min = 72.dp).padding(end = 8.dp).alignByBaseline(), style, quiet)
        Box(Modifier.alignByBaseline()) { body() }
    }
}

/** The head of one day in the week list; its entries follow as [EventRow]. A press opens the day. */
@Composable
fun WeekDayRow(date: LocalDate, tithi: Int?, today: LocalDate, empty: Boolean, onClick: () -> Unit, modifier: Modifier = Modifier) {
    val scheme = MaterialTheme.colorScheme
    val words = words()
    val isToday = date == today
    val nothing = if (empty) stringResource(R.string.nothing_planned) else null
    val present = if (isToday) stringResource(R.string.day_today) else null
    Column(
        modifier.fillMaxWidth().padding(horizontal = 4.dp).clip(MaterialTheme.shapes.medium)
            .then(if (isToday) Modifier.background(scheme.primaryContainer) else Modifier)
            .clickable(onClick = onClick).heightIn(min = 48.dp).padding(12.dp, 10.dp)
            .sentence("${words.weekday(date)} ${words.day(date)}", present, tithi?.let(words::tithi), nothing)
            .semantics { heading() },
    ) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            AppText(
                listOfNotNull(words.shortDate(date), present).joinToString(" · "), Modifier.weight(1f),
                MaterialTheme.typography.labelLarge, if (isToday) scheme.onPrimaryContainer else scheme.onSurface,
            )
            if (tithi != null) MoonDisc(tithi, size = 20.dp)
        }
        if (nothing != null) SecondLine(nothing, color = if (isToday) scheme.onPrimaryContainer else scheme.onSurfaceVariant)
    }
}
