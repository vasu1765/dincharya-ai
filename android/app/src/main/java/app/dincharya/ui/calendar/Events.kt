package app.dincharya.ui.calendar

import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyListScope
import androidx.compose.material3.Button
import androidx.compose.material3.MaterialTheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import app.dincharya.R
import app.dincharya.data.Appointment
import app.dincharya.data.NextTopic
import app.dincharya.data.TithiChange
import app.dincharya.ui.areas.hidingAmounts
import app.dincharya.ui.components.AppText
import app.dincharya.ui.components.DayEvent
import app.dincharya.ui.components.SecondLine
import app.dincharya.ui.components.SunTimes
import app.dincharya.ui.inIndia
import java.time.OffsetDateTime
import java.time.temporal.ChronoUnit

// What Today and the calendar share: the appointments and the sun of the API as the components want them.

/** [hideAmounts] hides one that was typed into a title, such as that of a bill. [next] are the next topics of the goals; the title of a study session is "Study: " and the goal, cut when it is long. */
@Composable
internal fun List<Appointment>.events(next: List<NextTopic> = emptyList(), hideAmounts: Boolean = false): List<DayEvent> = map { one ->
    val topic = next.find { one.title == it.goal || one.title == "Study: ${it.goal}" || one.title.endsWith("…") && "Study: ${it.goal}".startsWith(one.title.dropLast(1)) }
    val detail = when {
        one.cancelled -> stringResource(R.string.skipped_date)
        one.done -> stringResource(R.string.topic_done)                  // Done was pressed; a time that has passed is only "over"
        else -> topic?.let { stringResource(R.string.next_topic_is, it.topic) }
    }
    DayEvent(one.id, one.title.hidingAmounts(hideAmounts), one.starts.inIndia(), one.ends?.inIndia(), detail)
}

/** To the nearest minute, as Telegram shows them: 7:13:49 is 7:14. */
internal fun sun(sunrise: OffsetDateTime?, sunset: OffsetDateTime?) = SunTimes(sunrise?.nearestMinute(), sunset?.nearestMinute())

private fun OffsetDateTime.nearestMinute() = inIndia().plusSeconds(30).truncatedTo(ChronoUnit.MINUTES).toLocalTime()

/** The Tithis that begin after sunrise. What begins before is the Tithi at sunrise, which is named already. */
internal fun List<TithiChange>.after(sunrise: OffsetDateTime?) = filter { sunrise == null || it.at > sunrise }

/** A plain sentence between the rows of a list. */
@Composable
internal fun Sentence(text: String) = SecondLine(text, Modifier.fillMaxWidth().padding(16.dp, 12.dp))

/** The same as the whole-screen state, inside a list whose other part is known. */
internal fun LazyListScope.notHere(text: Int, onRetry: () -> Unit) = item("not here") {
    Column(Modifier.fillMaxWidth().padding(16.dp, 12.dp)) {
        AppText(stringResource(text))
        Button(onRetry, Modifier.padding(top = 12.dp).heightIn(min = 48.dp), shape = MaterialTheme.shapes.medium) {
            AppText(stringResource(R.string.try_again), style = MaterialTheme.typography.labelLarge)
        }
    }
}
