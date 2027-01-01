package app.dincharya.ui.components

import android.content.res.Resources
import androidx.compose.material3.LocalTextStyle
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.ReadOnlyComposable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.produceState
import androidx.compose.runtime.remember
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.LocalResources
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.text
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import app.dincharya.R
import app.dincharya.core.IST
import app.dincharya.ui.Language
import app.dincharya.ui.LocalLanguage
import app.dincharya.ui.inVoice
import java.time.Clock
import java.time.LocalDate
import java.time.LocalDateTime
import java.time.LocalTime
import java.time.YearMonth
import java.time.format.DateTimeFormatter
import java.time.temporal.ChronoUnit
import java.util.Locale
import kotlinx.coroutines.delay

/**
 * Dates, times, Tithis and amounts as the screens write them. Names follow the saved language;
 * digits, "6:30 AM" and the Indian grouping are the same in all (DESIGN section 8).
 */
class Words(private val resources: Resources) {
    private fun name(array: Int, index: Int) = resources.getStringArray(array)[index]
    private fun month(date: LocalDate) = name(R.array.months, date.monthValue - 1)
    private fun shortMonth(date: LocalDate) = name(R.array.months_short, date.monthValue - 1)

    /** 6:30 AM */
    fun time(time: LocalTime): String = CLOCK.format(time)
    fun time(moment: LocalDateTime): String = time(moment.toLocalTime())

    /** 4 March */
    fun day(date: LocalDate) = "${date.dayOfMonth} ${month(date)}"

    /** 30 June 2027 */
    fun longDay(date: LocalDate) = "${day(date)} ${date.year}"

    /** 4 Mar */
    fun shortDay(date: LocalDate) = "${date.dayOfMonth} ${shortMonth(date)}"

    /** Thu, 4 Mar; with the year when it is not that of [today]. */
    fun shortDate(date: LocalDate, today: LocalDate? = null) =
        "${shortWeekday(date)}, ${shortDay(date)}" + if (today == null || today.year == date.year) "" else " ${date.year}"

    /** today, tomorrow, yesterday, or the short date */
    fun relative(date: LocalDate, today: LocalDate): String = when (ChronoUnit.DAYS.between(today, date)) {
        0L -> resources.getString(R.string.day_today)
        1L -> resources.getString(R.string.day_tomorrow)
        -1L -> resources.getString(R.string.day_yesterday)
        else -> shortDate(date, today)
    }

    /** 8:10 AM today, otherwise Wed, 3 Mar, 8:10 AM */
    fun moment(at: LocalDateTime, today: LocalDate) =
        if (at.toLocalDate() == today) time(at) else "${shortDate(at.toLocalDate(), today)}, ${time(at)}"

    /** March 2027 */
    fun month(month: YearMonth) = "${month(month.atDay(1))} ${month.year}"

    /** Mar: under the day of a bill */
    fun monthOnly(date: LocalDate) = shortMonth(date)

    fun weekday(date: LocalDate) = name(R.array.weekdays, date.dayOfWeek.value - 1)

    fun shortWeekday(date: LocalDate) = name(R.array.weekdays_short, date.dayOfWeek.value - 1)

    /** How far the short names may grow in a seventh of the width: "Mangal" has less room than "Tue". */
    val weekdayLimit get() = if ((0..6).any { name(R.array.weekdays_short, it).length > 5 }) 1.1f else 1.5f

    /** 1 h 10 min */
    fun duration(minutes: Int): String = when {
        minutes < 60 -> resources.getString(R.string.minutes, minutes)
        minutes % 60 == 0 -> resources.getString(R.string.hours, minutes / 60)
        else -> resources.getString(R.string.hours_minutes, minutes / 60, minutes % 60)
    }

    /** Krishna Ekadashi, from the number 1 to 30 of the API */
    fun tithi(ordinal: Int) = name(R.array.tithis, ordinal - 1)

    /** ₹1,24,000; paise only when there are some */
    fun rupees(paise: Long): String {
        val whole = (paise / 100).toString()
        val head = whole.dropLast(3).reversed().chunked(2).joinToString(",").reversed()
        val part = paise % 100
        return "₹" + (if (head.isEmpty()) whole else "$head,${whole.takeLast(3)}") +
            if (part == 0L) "" else ".%02d".format(Locale.ROOT, part)
    }

    private companion object {
        val CLOCK: DateTimeFormatter = DateTimeFormatter.ofPattern("h:mm a", Locale.ENGLISH)
    }
}

/** The [Words] of the saved language. */
@Composable
fun words(): Words {
    val resources = LocalResources.current
    return remember(resources) { Words(resources) }
}

/** The time in India, renewed with each minute, so that "now" and "over" move also without a connection. */
@Composable
fun rememberNow(clock: Clock): LocalDateTime {
    val now by produceState(LocalDateTime.now(clock.withZone(IST)), clock) {
        while (true) {
            value = LocalDateTime.now(clock.withZone(IST))
            delay(60_000 - clock.millis() % 60_000)
        }
    }
    return now
}

/** From 130 % on a time stands above its title and a value below its name. */
internal val largeText: Boolean
    @Composable @ReadOnlyComposable get() = LocalDensity.current.fontScale >= 1.3f

/** A text of the app. It carries the language, so that TalkBack reads Hindi with a Hindi voice. */
@Composable
fun AppText(
    text: String,
    modifier: Modifier = Modifier,
    style: TextStyle = LocalTextStyle.current,
    color: Color = Color.Unspecified,
    align: TextAlign? = null,
    maxLines: Int = Int.MAX_VALUE,
) = Text(
    text.inVoice(LocalLanguage.current), modifier, color, textAlign = align, style = style, maxLines = maxLines,
    overflow = if (maxLines == Int.MAX_VALUE) TextOverflow.Clip else TextOverflow.Ellipsis,
)

/** One item is one sentence for TalkBack; what is drawn inside is silent. Put it after `clickable`. */
@Composable
internal fun Modifier.sentence(vararg parts: String?): Modifier {
    val language: Language = LocalLanguage.current
    val whole = parts.filterNot { it.isNullOrBlank() }.joinToString(", ")
    return clearAndSetSemantics { text = whole.inVoice(language) }
}
