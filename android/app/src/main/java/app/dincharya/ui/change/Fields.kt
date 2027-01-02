package app.dincharya.ui.change

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.selection.toggleable
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.Checkbox
import androidx.compose.material3.DatePicker
import androidx.compose.material3.DatePickerDialog
import androidx.compose.material3.DisplayMode
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilterChip
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.TextButton
import androidx.compose.material3.TimeInput
import androidx.compose.material3.TimePicker
import androidx.compose.material3.rememberDatePickerState
import androidx.compose.material3.rememberTimePickerState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import app.dincharya.R
import app.dincharya.ui.components.AppIcon
import app.dincharya.ui.components.AppText
import app.dincharya.ui.components.TextAtMost
import app.dincharya.ui.components.largeText
import java.time.Instant
import java.time.LocalDate
import java.time.LocalTime
import java.time.ZoneOffset

// The lines and dialogs of the form and of the settings that can be changed.

/** "Time   5:30 PM  >". What is still missing stands below the line, and TalkBack says it with the line. */
@Composable
internal fun PickRow(name: String, value: String, onClick: () -> Unit, missing: String? = null) = Column(
    Modifier.fillMaxWidth().clickable(role = Role.Button, onClick = onClick).heightIn(min = 52.dp).padding(start = 16.dp, top = 10.dp, end = 12.dp, bottom = 10.dp)
        .semantics(mergeDescendants = true) {},
    Arrangement.Center,
) {
    val strong = MaterialTheme.typography.bodyLarge.copy(fontWeight = FontWeight.Medium)
    val quiet = MaterialTheme.colorScheme.onSurfaceVariant
    Row(verticalAlignment = Alignment.CenterVertically) {
        if (largeText) Column(Modifier.weight(1f)) { AppText(name, color = quiet); AppText(value, style = strong) }
        else { AppText(name, color = quiet); AppText(value, Modifier.weight(1f).padding(start = 16.dp), strong, align = TextAlign.End) }
        Spacer(Modifier.width(8.dp))
        AppIcon(R.drawable.chevron_right, tint = quiet)
    }
    if (missing != null) MissingText(missing)
}

@Composable
internal fun MissingText(text: String, modifier: Modifier = Modifier) = AppText(
    text, modifier.semantics { liveRegion = LiveRegionMode.Polite }, MaterialTheme.typography.bodyMedium, MaterialTheme.colorScheme.error,
)

/** Several of a list. */
@Composable
internal fun MarkRow(text: String, on: Boolean, onChange: (Boolean) -> Unit) = Row(
    Modifier.fillMaxWidth().toggleable(on, role = Role.Checkbox, onValueChange = onChange).heightIn(min = 48.dp).padding(horizontal = 16.dp),
    verticalAlignment = Alignment.CenterVertically,
) {
    Checkbox(on, null)
    Spacer(Modifier.width(14.dp))
    AppText(text)
}

/** The seven weekdays in one row. With large text or on a narrow phone they wrap. */
@Composable
internal fun WeekdayMarks(labels: List<String>, names: List<String>, chosen: (Int) -> Boolean, onChange: (Int) -> Unit) {
    if (largeText || LocalConfiguration.current.screenWidthDp < 360) return MarkChips(labels, names, chosen, onChange)
    val scheme = MaterialTheme.colorScheme
    Row(Modifier.fillMaxWidth().padding(8.dp, 4.dp)) {
        labels.forEachIndexed { index, label ->
            val on = chosen(index)
            val shape = MaterialTheme.shapes.medium
            Box(
                Modifier.weight(1f).heightIn(min = 48.dp).selectable(on, role = Role.Checkbox) { onChange(index) }.padding(horizontal = 2.dp)
                    .border(1.dp, if (on) scheme.secondaryContainer else scheme.outlineVariant, shape).background(if (on) scheme.secondaryContainer else Color.Transparent, shape)
                    .heightIn(min = 48.dp),
                Alignment.Center,
            ) {
                AppText(
                    label, Modifier.semantics { contentDescription = names[index] }, MaterialTheme.typography.labelLarge.copy(fontWeight = if (on) FontWeight.Bold else FontWeight.Medium),
                    if (on) scheme.onSecondaryContainer else scheme.onSurfaceVariant,
                )
            }
        }
    }
}

/** Short choices beside each other: weekdays, days of the month. [names] are said by TalkBack. */
@OptIn(ExperimentalLayoutApi::class)
@Composable
internal fun MarkChips(labels: List<String>, names: List<String>, chosen: (Int) -> Boolean, onChange: (Int) -> Unit) =
    FlowRow(Modifier.fillMaxWidth().padding(16.dp, 4.dp), Arrangement.spacedBy(6.dp), Arrangement.spacedBy(6.dp)) {
        labels.forEachIndexed { index, label ->
            FilterChip(
                chosen(index), { onChange(index) }, { AppText(label, Modifier.semantics { contentDescription = names[index] }) },
                Modifier.heightIn(min = 48.dp).widthIn(min = 48.dp), shape = MaterialTheme.shapes.medium,
            )
        }
    }

/** "Every 2 weeks" with less and more. */
@Composable
internal fun StepRow(text: String, value: Int, range: IntRange, onChange: (Int) -> Unit) = Row(
    Modifier.fillMaxWidth().heightIn(min = 48.dp).padding(start = 16.dp, end = 4.dp), verticalAlignment = Alignment.CenterVertically,
) {
    AppText(text, Modifier.weight(1f).semantics { liveRegion = LiveRegionMode.Polite })
    val less = stringResource(R.string.less)
    val more = stringResource(R.string.more)
    IconButton({ onChange(value - 1) }, Modifier.size(48.dp).semantics { contentDescription = "$less: $text" }, enabled = value > range.first) {
        AppIcon(R.drawable.remove)
    }
    IconButton({ onChange(value + 1) }, Modifier.size(48.dp).semantics { contentDescription = "$more: $text" }, enabled = value < range.last) {
        AppIcon(R.drawable.add)
    }
}

/** The one button at the bottom. It takes its own room and covers nothing. */
@Composable
internal fun BottomButton(text: String, enabled: Boolean = true, onClick: () -> Unit) = Button(
    onClick, Modifier.fillMaxWidth().padding(16.dp, 8.dp, 16.dp, 12.dp).heightIn(min = 48.dp), enabled, MaterialTheme.shapes.medium,
) { AppText(text, style = MaterialTheme.typography.labelLarge) }

/** The quiet and the filled button. With large text one below the other, the filled one on top. */
@Composable
internal fun TwoButtons(no: String, onNo: () -> Unit, yes: String?, onYes: () -> Unit, enabled: Boolean = true, modifier: Modifier = Modifier) {
    val quiet = @Composable { space: Modifier ->
        OutlinedButton(
            onNo, space.heightIn(min = 48.dp), enabled, MaterialTheme.shapes.medium, border = BorderStroke(1.dp, MaterialTheme.colorScheme.outline),
        ) { AppText(no, style = MaterialTheme.typography.labelLarge, align = TextAlign.Center) }
    }
    val filled = @Composable { space: Modifier ->
        if (yes != null) Button(onYes, space.heightIn(min = 48.dp), enabled, MaterialTheme.shapes.medium) {
            AppText(yes, style = MaterialTheme.typography.labelLarge, align = TextAlign.Center)
        }
    }
    if (largeText) Column(modifier.fillMaxWidth(), Arrangement.spacedBy(4.dp)) { filled(Modifier.fillMaxWidth()); quiet(Modifier.fillMaxWidth()) }
    else Row(modifier.fillMaxWidth(), Arrangement.spacedBy(12.dp)) { quiet(Modifier.weight(1f)); filled(Modifier.weight(1f)) }
}

/** With large text and on a narrow phone the calendar and the clock have no room: then the dialog begins with fields to type in. */
private val narrow @Composable get() = largeText || LocalConfiguration.current.screenWidthDp < 360 || LocalConfiguration.current.screenHeightDp < 560

@OptIn(ExperimentalMaterial3Api::class)
@Composable
internal fun DateDialog(start: LocalDate?, today: LocalDate, onClose: () -> Unit, onDate: (LocalDate) -> Unit) {
    val state = rememberDatePickerState(
        initialSelectedDateMillis = start?.atStartOfDay()?.toInstant(ZoneOffset.UTC)?.toEpochMilli(),
        initialDisplayedMonthMillis = (start ?: today).atStartOfDay().toInstant(ZoneOffset.UTC).toEpochMilli(),
        yearRange = minOf(start?.year ?: today.year, today.year)..today.year + 20,
        initialDisplayMode = if (narrow) DisplayMode.Input else DisplayMode.Picker,
    )
    DatePickerDialog(
        onClose,
        confirmButton = {
            DialogWord(R.string.done_choosing, state.selectedDateMillis != null) {
                state.selectedDateMillis?.let { onDate(Instant.ofEpochMilli(it).atZone(ZoneOffset.UTC).toLocalDate()) }
            }
        },
        dismissButton = { DialogWord(R.string.settings_cancel, onClick = onClose) },
    ) { TextAtMost(1.3f) { DatePicker(state, Modifier.verticalScroll(rememberScrollState())) } }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
internal fun TimeDialog(start: LocalTime?, onClose: () -> Unit, onTime: (LocalTime) -> Unit) {
    val state = rememberTimePickerState(start?.hour ?: 9, start?.minute ?: 0, is24Hour = false)
    val small = narrow
    var typing by rememberSaveable { mutableStateOf(small) }
    AlertDialog(
        onClose,
        title = { AppText(stringResource(R.string.pick_time), style = MaterialTheme.typography.titleLarge) },
        text = {
            Column(Modifier.fillMaxWidth().verticalScroll(rememberScrollState()), horizontalAlignment = Alignment.CenterHorizontally) {
                TextAtMost(1.3f) { if (typing) TimeInput(state) else TimePicker(state) }
                if (!typing) TextButton({ typing = true }, Modifier.heightIn(min = 48.dp)) {
                    AppText(stringResource(R.string.type_instead), style = MaterialTheme.typography.labelLarge)
                }
            }
        },
        confirmButton = { DialogWord(R.string.done_choosing) { onTime(LocalTime.of(state.hour, state.minute)) } },
        dismissButton = { DialogWord(R.string.settings_cancel, onClick = onClose) },
        containerColor = MaterialTheme.colorScheme.surfaceContainer,
    )
}

@Composable
private fun DialogWord(text: Int, enabled: Boolean = true, onClick: () -> Unit) =
    TextButton(onClick, Modifier.heightIn(min = 48.dp), enabled) { AppText(stringResource(text), style = MaterialTheme.typography.labelLarge) }
