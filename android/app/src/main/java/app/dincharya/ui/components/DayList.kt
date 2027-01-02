package app.dincharya.ui.components

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyListScope
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.rotate
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.stateDescription
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import app.dincharya.R
import app.dincharya.ui.theme.extra
import java.time.LocalDate
import java.time.LocalDateTime
import java.time.LocalTime
import java.time.temporal.ChronoUnit

/** One appointment of a day, times in India. [detail] is a second line of its own: "next topic Sampling", "cancelled". */
data class DayEvent(
    val id: String,
    val title: String,
    val start: LocalDateTime,
    val end: LocalDateTime? = null,
    val detail: String? = null,
) {
    /** An entry without a length is over after its start. */
    fun isOver(now: LocalDateTime) = (end ?: start) < now
}

/** Null where the calculation is missing or uncertain: then there is no line and no night colour on that side. */
data class SunTimes(val sunrise: LocalTime?, val sunset: LocalTime?) {
    fun isNight(at: LocalTime) = (sunrise != null && at < sunrise) || (sunset != null && at >= sunset)
}

/** The rows of a day in the order of the clock; TalkBack reads them in this order. */
internal sealed interface DayRow {
    val night: Boolean get() = false

    data class Earlier(val count: Int, val open: Boolean) : DayRow
    data class Sunrise(val at: LocalTime) : DayRow
    data class Sunset(val at: LocalTime) : DayRow { override val night get() = true }
    data class Now(val at: LocalTime, override val night: Boolean) : DayRow
    data class Event(val event: DayEvent, override val night: Boolean, val over: Boolean) : DayRow
    data object NightEnd : DayRow { override val night get() = true }
}

/**
 * [now] adds its line only on its own date. With [earlierOpen] not null what is over is folded into one line,
 * as on Today, and only what is still ahead of the sun is shown.
 */
internal fun dayRows(
    date: LocalDate, events: List<DayEvent>, sun: SunTimes?, now: LocalDateTime?, earlierOpen: Boolean?,
): List<DayRow> {
    val present = now?.takeIf { it.toLocalDate() == date }
    fun night(at: LocalDateTime) = at.toLocalDate() == date && sun?.isNight(at.toLocalTime()) == true ||
        at.toLocalDate() < date && sun?.sunrise != null                       // it began the evening before
    val timed = buildList<Triple<LocalDateTime, Int, DayRow>> {
        sun?.sunrise?.let { add(Triple(date.atTime(it), 0, DayRow.Sunrise(it))) }
        sun?.sunset?.let { add(Triple(date.atTime(it), 0, DayRow.Sunset(it))) }
        present?.let { add(Triple(it, 1, DayRow.Now(it.toLocalTime(), night(it)))) }
        for (e in events) add(Triple(e.start, 2, DayRow.Event(e, night(e.start), now != null && e.isOver(now))))
    }.sortedWith(compareBy({ it.first }, { it.second }))
    val earlier = timed.count { (it.third as? DayRow.Event)?.over == true }
    val shown = timed.filter { (at, _, row) ->
        earlierOpen != false || present == null ||
            if (row is DayRow.Event) !row.over else at >= present
    }.map { it.third }
    return buildList {
        if (earlierOpen != null && earlier > 0) add(DayRow.Earlier(earlier, earlierOpen))
        addAll(shown)
        if (shown.lastOrNull()?.night == true) add(DayRow.NightEnd)
    }
}

/**
 * The day as an almanac shows it: night, sunrise, entries, now, sunset, night. Call it inside a `LazyColumn`.
 * On Today give [earlierOpen] and [onEarlier]; in the calendar leave them out.
 * [action] is the place of Later and Done, Move and Skip from M12 on.
 */
fun LazyListScope.dayList(
    date: LocalDate,
    events: List<DayEvent>,
    sun: SunTimes?,
    now: LocalDateTime?,
    onEvent: (DayEvent) -> Unit,
    earlierOpen: Boolean? = null,
    onEarlier: () -> Unit = {},
    action: (@Composable (DayEvent) -> Unit)? = null,
) = items(
    dayRows(date, events, sun, now, earlierOpen),
    key = { if (it is DayRow.Event) "event ${it.event.id}" else it::class.simpleName!! },
    contentType = { it::class },
) { row ->
    Column(if (row.night) Modifier.fillMaxWidth().background(MaterialTheme.extra.night) else Modifier.fillMaxWidth()) {
        when (row) {
            is DayRow.Earlier -> EarlierLine(row.count, row.open, onEarlier)
            is DayRow.Sunrise -> SunLine(stringResource(R.string.sunrise, words().time(row.at)))
            is DayRow.Sunset -> SunLine(stringResource(R.string.sunset, words().time(row.at)))
            is DayRow.Now -> NowLine(row.at)
            is DayRow.Event -> EventRow(row.event, { onEvent(row.event) }, over = row.over, day = date, action = action)
            DayRow.NightEnd -> Spacer(Modifier.height(if (earlierOpen == null) 40.dp else 8.dp))
        }
    }
}

/** Time, title, end. [day] is the date of the list: another date of the start or the end is written out. */
@Composable
fun EventRow(
    event: DayEvent,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
    over: Boolean = false,
    day: LocalDate = event.start.toLocalDate(),
    action: (@Composable (DayEvent) -> Unit)? = null,
) = Column(modifier.fillMaxWidth()) {
    val words = words()
    fun at(moment: LocalDateTime) = words.moment(moment, day)
    val end = event.end?.takeIf { it != event.start }
    val until = end?.let { stringResource(R.string.until, at(it)) }
    val from = event.start.takeIf { it.toLocalDate() != day }?.let { stringResource(R.string.since, words.shortDate(it.toLocalDate())) }
    val second = listOfNotNull(from, until, event.detail).joinToString(" · ")
    val time = words.time(event.start)
    val row = Modifier.fillMaxWidth().clickable(onClick = onClick).heightIn(min = 48.dp).padding(16.dp, 10.dp)
        .sentence(
            if (end == null) time else stringResource(R.string.from_to, time, at(end)), event.title, from, event.detail,
            if (over) stringResource(R.string.over) else null,
        )
    val quiet = MaterialTheme.colorScheme.onSurfaceVariant
    val clock = MaterialTheme.typography.bodyMedium.copy(fontWeight = FontWeight.Medium, lineHeight = MaterialTheme.typography.titleMedium.lineHeight)
    val body = @Composable { space: Modifier ->
        Column(space) {
            AppText(
                event.title, color = if (over) quiet else androidx.compose.ui.graphics.Color.Unspecified,
                style = if (over) MaterialTheme.typography.bodyLarge else MaterialTheme.typography.titleMedium,
            )
            if (second.isNotEmpty()) SecondLine(second)
        }
    }
    if (largeText) Column(row) {
        AppText(time, style = clock, color = quiet)
        body(Modifier)
    } else Row(row) {
        AppText(time, Modifier.width(72.dp).alignByBaseline(), clock, quiet)
        body(Modifier.weight(1f).alignByBaseline())
    }
    action?.invoke(event)
}

/** What is running now (the one that began last), otherwise what comes next; null when nothing is ahead. */
fun nextEvent(events: List<DayEvent>, now: LocalDateTime): DayEvent? {
    val ahead = events.filter { !it.isOver(now) }.sortedBy { it.start }
    return ahead.lastOrNull { it.start <= now } ?: ahead.firstOrNull()
}

/**
 * The one highlighted row at the top of Today: time, title and "in 40 min", or "now" while it is running.
 * Take [event] from [nextEvent] and [now] from [rememberNow]; the phone's clock may move this also when offline.
 */
@Composable
fun NextRow(
    event: DayEvent,
    now: LocalDateTime,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
    action: (@Composable (DayEvent) -> Unit)? = null,
) = Column(modifier.fillMaxWidth()) {
    val words = words()
    val scheme = MaterialTheme.colorScheme
    val seconds = ChronoUnit.SECONDS.between(now, event.start)
    val wait = when {
        seconds <= 0 -> stringResource(R.string.next_now)
        seconds < 24 * 3600 -> stringResource(R.string.next_in, words.duration(((seconds + 59) / 60).toInt()))
        else -> null                                                       // the date says it
    }
    val time = words.moment(event.start, now.toLocalDate())
    val end = event.end?.takeIf { it != event.start }?.let { stringResource(R.string.until, words.moment(it, now.toLocalDate())) }
    val second = listOfNotNull(wait, end, event.detail)
    val frame = Modifier.fillMaxWidth().padding(8.dp, 4.dp).clip(MaterialTheme.shapes.medium).background(scheme.primaryContainer)
        .clickable(onClick = onClick).heightIn(min = 56.dp).padding(start = 8.dp, top = 10.dp, end = 4.dp, bottom = 10.dp)
    val clock = MaterialTheme.typography.bodyMedium.copy(fontWeight = FontWeight.SemiBold, lineHeight = MaterialTheme.typography.titleMedium.lineHeight)
    val label = stringResource(if (seconds <= 0) R.string.next_running else R.string.next)
    val body = @Composable { space: Modifier ->
        Column(space) {
            AppText(event.title, style = MaterialTheme.typography.titleMedium.copy(fontWeight = FontWeight.SemiBold), color = scheme.onPrimaryContainer)
            if (second.isNotEmpty()) AppText(second.joinToString(" · "), style = MaterialTheme.typography.bodyMedium, color = scheme.onPrimaryContainer)
        }
    }
    Row(frame.sentence(label, time, event.title, *second.toTypedArray()), verticalAlignment = Alignment.CenterVertically) {
        Column(Modifier.weight(1f)) {
            AppText(label, style = MaterialTheme.typography.labelMedium.copy(fontWeight = FontWeight.SemiBold), color = scheme.onPrimaryContainer)
            if (largeText || event.start.toLocalDate() != now.toLocalDate()) {
                AppText(time, style = clock, color = scheme.onPrimaryContainer)
                body(Modifier)
            } else Row {
                AppText(time, Modifier.width(72.dp).alignByBaseline(), clock, scheme.onPrimaryContainer)
                body(Modifier.weight(1f).alignByBaseline())
            }
        }
        AppIcon(R.drawable.chevron_right, tint = scheme.onPrimaryContainer)
    }
    action?.invoke(event)
}

/** A real line in the list, with its time below it. */
@Composable
internal fun SunLine(text: String) = Column(Modifier.fillMaxWidth()) {
    HorizontalDivider(thickness = 1.5.dp, color = MaterialTheme.extra.sun)
    AppText(text, Modifier.padding(16.dp, 5.dp), MaterialTheme.typography.labelMedium.copy(fontWeight = FontWeight.SemiBold), MaterialTheme.extra.sun)
}

@Composable
internal fun NowLine(at: LocalTime) = Row(
    Modifier.fillMaxWidth().padding(start = 16.dp, top = 4.dp, bottom = 4.dp), verticalAlignment = Alignment.CenterVertically,
) {
    val color = MaterialTheme.colorScheme.primary
    AppText(stringResource(R.string.now, words().time(at)), style = MaterialTheme.typography.labelMedium.copy(fontWeight = FontWeight.SemiBold), color = color)
    Spacer(Modifier.width(12.dp))
    HorizontalDivider(Modifier.weight(1f), 1.5.dp, color)
}

/** "2 earlier today": what is over, folded into one line. Over is not done, so there is no check mark. */
@Composable
internal fun EarlierLine(count: Int, open: Boolean, onClick: () -> Unit) {
    val state = stringResource(if (open) R.string.opened else R.string.folded)
    val quiet = MaterialTheme.colorScheme.onSurfaceVariant
    Row(
        Modifier.fillMaxWidth().clickable(onClick = onClick).heightIn(min = 48.dp).padding(16.dp, 8.dp)
            .semantics(mergeDescendants = true) { stateDescription = state },
        verticalAlignment = Alignment.CenterVertically,
    ) {
        SecondLine(pluralStringResource(R.plurals.earlier_today, count, count), Modifier.weight(1f))
        AppIcon(R.drawable.chevron_right, tint = quiet, modifier = Modifier.rotate(if (open) -90f else 90f))
    }
}
