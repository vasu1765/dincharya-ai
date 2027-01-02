package app.dincharya.ui.components

import androidx.annotation.DrawableRes
import androidx.annotation.StringRes
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.ReadOnlyComposable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import app.dincharya.R
import app.dincharya.ui.Routes
import app.dincharya.ui.theme.extra

/** The four parts beside the calendar, in their fixed order. */
enum class Part(
    val route: String,
    @param:StringRes val title: Int,
    @param:DrawableRes val icon: Int,
    @param:StringRes internal val off: Int,
    @param:StringRes internal val purpose: Int,
    @param:StringRes internal val kept: Int,
    internal val command: String,
) {
    Learning(Routes.LEARNING, R.string.learning, R.drawable.school, R.string.learning_off, R.string.learning_purpose, R.string.learning_kept, "/settings study on"),
    Routines(Routes.ROUTINES, R.string.routines, R.drawable.self_improvement, R.string.routines_off, R.string.routines_purpose, R.string.routines_kept, "/settings arogya on"),
    Bills(Routes.BILLS, R.string.bills, R.drawable.receipt_long, R.string.bills_off, R.string.bills_purpose, R.string.bills_kept, "/settings vittiya on"),
    Reflection(Routes.REFLECTION, R.string.reflection, R.drawable.edit_note, R.string.reflection_off, R.string.reflection_purpose, R.string.reflection_kept, "/chintan time 9:30 PM");

    /** For the icon, its marks and one status word; never for a surface or a title. */
    val color: Color
        @Composable @ReadOnlyComposable get() = with(MaterialTheme.extra) {
            when (this@Part) {
                Learning -> learning
                Routines -> routines
                Bills -> bills
                Reflection -> reflection
            }
        }
}

/**
 * The line of a part on Today, in Areas and in a schedule. No [lines]: "not available now".
 * [action] is the place of Log, Recall, Pay and Write from M13 on.
 */
@Composable
fun PartRow(
    part: Part,
    lines: List<String>,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
    title: String = stringResource(part.title),
    action: (@Composable () -> Unit)? = null,
) = Row(modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
    Row(
        Modifier.weight(1f).clickable(onClick = onClick).heightIn(min = 56.dp)
            .padding(start = 16.dp, top = 12.dp, end = 12.dp, bottom = 12.dp).semantics(mergeDescendants = true) {},
    ) {
        AppIcon(part.icon, tint = part.color)
        Spacer(Modifier.width(16.dp))
        TitleAndLines(title, lines.ifEmpty { listOf(stringResource(R.string.not_available)) }, Modifier.weight(1f))
        AppIcon(R.drawable.chevron_right, tint = MaterialTheme.colorScheme.onSurfaceVariant)
    }
    action?.invoke()
}

/** Between two lines of a list. */
@Composable
fun RowDivider() = HorizontalDivider(thickness = 1.dp, color = MaterialTheme.colorScheme.outlineVariant)

@Composable
internal fun TitleAndLines(title: String, lines: List<String>, modifier: Modifier = Modifier) = Column(modifier) {
    AppText(title, style = MaterialTheme.typography.titleMedium)
    for (line in lines) SecondLine(line)
}

@Composable
internal fun SecondLine(text: String, modifier: Modifier = Modifier, color: Color = MaterialTheme.colorScheme.onSurfaceVariant) =
    AppText(text, modifier, MaterialTheme.typography.bodyMedium, color)

/** One schedule in the list: title, then the repeat and the next date with the reminders. */
@Composable
fun ScheduleRow(title: String, lines: List<String>, onClick: () -> Unit, modifier: Modifier = Modifier) = Row(
    modifier.fillMaxWidth().clickable(onClick = onClick).heightIn(min = 48.dp)
        .padding(start = 16.dp, top = 8.dp, end = 12.dp, bottom = 8.dp).semantics(mergeDescendants = true) {},
    verticalAlignment = Alignment.CenterVertically,
) {
    TitleAndLines(title, lines, Modifier.weight(1f))
    Spacer(Modifier.width(8.dp))
    AppIcon(R.drawable.chevron_right, tint = MaterialTheme.colorScheme.onSurfaceVariant)
}

/**
 * "Name: value". With large text the value stands below its name. With [onClick] it opens something and shows an arrow.
 */
@Composable
fun FactRow(name: String, value: String, modifier: Modifier = Modifier, onClick: (() -> Unit)? = null) {
    val frame = modifier.fillMaxWidth()
        .then(if (onClick == null) Modifier else Modifier.clickable(role = Role.Button, onClick = onClick).heightIn(min = 48.dp))
        .padding(16.dp, 6.dp).semantics(mergeDescendants = true) {}
    val strong = MaterialTheme.typography.bodyLarge.copy(fontWeight = FontWeight.Medium)
    val quiet = MaterialTheme.colorScheme.onSurfaceVariant
    val arrow = @Composable { if (onClick != null) AppIcon(R.drawable.chevron_right, tint = quiet) }
    if (largeText) Row(frame, verticalAlignment = Alignment.CenterVertically) {
        Column(Modifier.weight(1f)) {
            AppText(name, color = quiet)
            AppText(value, style = strong)
        }
        arrow()
    } else Row(frame, Arrangement.spacedBy(16.dp), if (onClick == null) Alignment.Top else Alignment.CenterVertically) {
        AppText(name, color = quiet)
        AppText(value, Modifier.weight(1f), strong, align = androidx.compose.ui.text.style.TextAlign.End)
        arrow()
    }
}
