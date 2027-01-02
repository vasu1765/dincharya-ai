package app.dincharya.ui.components

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxScope
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.consumeWindowInsets
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.ime
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawing
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.sizeIn
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.layout.windowInsetsPadding
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.selection.selectableGroup
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.LocalTextStyle
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.NavigationBarDefaults
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Surface
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.ReadOnlyComposable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.layout.Measurable
import androidx.compose.ui.layout.MeasureResult
import androidx.compose.ui.layout.MeasureScope
import androidx.compose.ui.layout.layout
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.rememberTextMeasurer
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.Constraints
import androidx.compose.ui.unit.Density
import androidx.compose.ui.unit.dp
import app.dincharya.R
import app.dincharya.data.Loaded
import app.dincharya.ui.LocalLanguage
import app.dincharya.ui.Place
import app.dincharya.ui.inVoice
import app.dincharya.ui.theme.extra
import java.time.LocalDate
import java.time.LocalDateTime

/** The frame of every screen. The bar hides while the keyboard is open; the content is at most 600 dp wide. */
@Composable
fun AppScaffold(selected: Place, onSelect: (Place) -> Unit, content: @Composable BoxScope.() -> Unit) {
    val typing = WindowInsets.ime.getBottom(LocalDensity.current) > 0
    Scaffold(
        contentWindowInsets = WindowInsets.safeDrawing,
        bottomBar = { if (!typing) MainBar(selected, onSelect) },
    ) { space ->
        Box(Modifier.fillMaxSize().padding(space).consumeWindowInsets(space), Alignment.TopCenter) {
            Box(Modifier.widthIn(max = 600.dp).fillMaxSize(), content = content)
        }
    }
}

/**
 * Five entries. The labels grow with the phone's setting and may take two lines. Where one of them does not fit, all
 * entries show only their sign and the chosen one its label as well, which may then be wider than its fifth.
 * TalkBack reads every name.
 */
@Composable
fun MainBar(selected: Place, onSelect: (Place) -> Unit) = Surface(color = MaterialTheme.colorScheme.surfaceContainer) {
    val labels = Place.entries.associateWith { stringResource(it.label) }
    val style = MaterialTheme.typography.labelMedium.copy(fontWeight = FontWeight.SemiBold, textAlign = TextAlign.Center)
    val measurer = rememberTextMeasurer()
    val language = LocalLanguage.current
    BoxWithConstraints(Modifier.windowInsetsPadding(NavigationBarDefaults.windowInsets).fillMaxWidth()) {
        val bar = constraints.maxWidth
        val fifth = bar / Place.entries.size
        val edge = with(LocalDensity.current) { 2.dp.roundToPx() }
        val fit = labels.values.all {
            val text = measurer.measure(it.inVoice(language), LocalTextStyle.current.merge(style), constraints = Constraints(maxWidth = fifth - 2 * edge))
            text.lineCount <= 2 && text.multiParagraph.intrinsics.minIntrinsicWidth <= fifth - 2 * edge          // no word is broken
        }
        Row(Modifier.fillMaxWidth().selectableGroup()) {
            for (place in Place.entries) BarEntry(
                place, labels.getValue(place), place == selected, fit, style, { onSelect(place) }, Modifier.weight(1f),
            ) { text, space ->
                // the label under its sign, but inside the bar
                val label = text.measure(Constraints(maxWidth = if (fit) fifth - 2 * edge else bar - 8 * edge))
                val left = place.ordinal * fifth
                val x = ((space.maxWidth - label.width) / 2)
                layout(space.maxWidth, label.height) {
                    label.place(if (fit) x else x.coerceIn(4 * edge - left, bar - 4 * edge - label.width - left), 0)
                }
            }
        }
    }
}

@Composable
private fun BarEntry(
    place: Place, label: String, chosen: Boolean, fit: Boolean, style: TextStyle, onClick: () -> Unit, modifier: Modifier,
    position: MeasureScope.(Measurable, Constraints) -> MeasureResult,
) {
    val scheme = MaterialTheme.colorScheme
    val name = if (fit || chosen) Modifier else Modifier.semantics { contentDescription = label }
    Column(
        modifier.selectable(chosen, role = Role.Tab, onClick = onClick).then(name).heightIn(min = 80.dp).padding(top = 10.dp, bottom = 8.dp),
        Arrangement.spacedBy(4.dp), Alignment.CenterHorizontally,
    ) {
        Box(
            Modifier.size(56.dp, 32.dp).background(if (chosen) scheme.primaryContainer else Color.Transparent, CircleShape), Alignment.Center,
        ) { AppIcon(place.icon, tint = if (chosen) scheme.onPrimaryContainer else scheme.onSurfaceVariant) }
        if (fit || chosen) AppText(
            label, Modifier.layout(position), if (chosen) style else style.copy(fontWeight = FontWeight.Medium),
            if (chosen) scheme.onSurface else scheme.onSurfaceVariant,
        )
    }
}

/** Inside, text grows with the phone's setting up to this factor only. For the few places with a fixed width. */
@Composable
internal fun TextAtMost(factor: Float, content: @Composable () -> Unit) {
    val density = LocalDensity.current
    CompositionLocalProvider(
        LocalDensity provides if (density.fontScale > factor) Density(density.density, factor) else density,
        content = content,
    )
}

/**
 * The large title of Today and the calendar: a date or a month, with the weekday below.
 * [onTitle] goes to today where that makes sense. [trailing] holds [ConnectionButton] or [Arrows].
 */
@Composable
fun DateHeader(
    title: String,
    modifier: Modifier = Modifier,
    subtitle: String? = null,
    onTitle: (() -> Unit)? = null,
    trailing: @Composable () -> Unit = {},
) = Row(modifier.fillMaxWidth().padding(start = 16.dp, top = 12.dp, end = 4.dp, bottom = 12.dp)) {
    val label = stringResource(R.string.go_to_today)
    Column(
        Modifier.weight(1f)
            .then(if (onTitle == null) Modifier else Modifier.clickable(onClickLabel = label, onClick = onTitle))
            .heightIn(min = 48.dp)
            .semantics(mergeDescendants = true) { heading() },
        Arrangement.spacedBy((-6).dp),                                   // the font leaves much room below the large line
    ) {
        AppText(title, style = MaterialTheme.typography.headlineLarge)
        if (subtitle != null) AppText(subtitle, color = MaterialTheme.colorScheme.onSurfaceVariant)
    }
    trailing()
}

/** One step back and one ahead: day, week, month or year. Null: no step that way. */
@Composable
fun Arrows(before: String, onBefore: (() -> Unit)?, after: String, onAfter: (() -> Unit)?) = Row {
    if (onBefore != null) IconButton(onBefore, Modifier.size(48.dp)) { AppIcon(R.drawable.chevron_left, before) }
    if (onAfter != null) IconButton(onAfter, Modifier.size(48.dp)) { AppIcon(R.drawable.chevron_right, after) }
}

/** The title of every other screen. Without [onBack] it is the first screen of its entry. [off]: the part is switched off. */
@Composable
fun PartTopBar(
    title: String,
    modifier: Modifier = Modifier,
    part: Part? = null,
    off: Boolean = false,
    onBack: (() -> Unit)? = null,
    actions: @Composable () -> Unit = {},
) = Row(
    modifier.fillMaxWidth().heightIn(min = 60.dp).padding(start = if (onBack == null) 16.dp else 4.dp, top = 8.dp, end = 4.dp, bottom = 4.dp),
    verticalAlignment = Alignment.CenterVertically,
) {
    if (onBack != null) IconButton(onBack, Modifier.size(48.dp)) { AppIcon(R.drawable.arrow_back, stringResource(R.string.back)) }
    if (part != null) {
        AppIcon(part.icon, tint = if (off) MaterialTheme.colorScheme.onSurfaceVariant else part.color)
        Spacer(Modifier.width(8.dp))
    }
    AppText(title, Modifier.weight(1f).padding(top = 5.dp).semantics { heading() }, MaterialTheme.typography.headlineSmall)
    actions()
}

/** `Checking`: saved data is shown and the laptop has not answered yet. It is not called connected before. */
enum class Cloud(internal val word: Int) {
    Connected(R.string.connected), Checking(R.string.checking), Offline(R.string.offline);

    companion object {
        fun of(answer: Loaded<*>) = when {
            answer.problem != null -> Offline
            answer.saved || answer.data == null -> Checking
            else -> Connected
        }
    }
}

/**
 * The cloud on Today and in the Assistant, with the state and its time in words. Offline the line below says it, so here is only
 * the sign. [wide]: on a line of its own under the title, where there is no room beside it: see [roomBesideTitle].
 */
@Composable
fun ConnectionButton(cloud: Cloud, asOf: LocalDateTime?, today: LocalDate, onClick: () -> Unit, wide: Boolean = false) {
    val state = stringResource(cloud.word)
    val moment = asOf?.let { words().moment(it, today) }
    val time = moment?.let { ", " + stringResource(R.string.as_of, it) }.orEmpty()
    val opens = stringResource(R.string.opens_connection)
    val quiet = MaterialTheme.colorScheme.onSurfaceVariant
    val sign = @Composable { AppIcon(if (cloud == Cloud.Offline) R.drawable.cloud_off else R.drawable.cloud_done, tint = quiet) }
    Row(
        Modifier.clickable(onClick = onClick).semantics { contentDescription = "$state$time. $opens" }
            .sizeIn(48.dp, 48.dp).padding(horizontal = if (wide) 16.dp else 12.dp),
        Arrangement.spacedBy(8.dp, Alignment.CenterHorizontally), Alignment.CenterVertically,
    ) {
        val style = MaterialTheme.typography.labelMedium
        if (wide) sign()
        if (cloud != Cloud.Offline) Column(Modifier.clearAndSetSemantics {}, horizontalAlignment = if (wide) Alignment.Start else Alignment.End) {
            AppText(state, style = style, color = quiet)
            if (moment != null) AppText(moment, style = style.copy(fontWeight = FontWeight.Normal), color = quiet)
        }
        if (!wide) sign()
    }
}

/** False with large text and on a narrow phone. */
internal val roomBesideTitle: Boolean
    @Composable @ReadOnlyComposable get() = !largeText && LocalConfiguration.current.screenWidthDp >= 360

/** The free space at the end of a list, so that its last line is not at the edge. */
internal val LIST_END = PaddingValues(bottom = 24.dp)

/** "Offline · as of 8:10 AM". TalkBack says it once when it appears. */
@Composable
fun StaleBanner(asOf: LocalDateTime, today: LocalDate, modifier: Modifier = Modifier) =
    Surface(modifier.fillMaxWidth(), color = MaterialTheme.extra.notice, contentColor = MaterialTheme.extra.onNotice) {
        Row(
            Modifier.semantics(mergeDescendants = true) { liveRegion = LiveRegionMode.Polite }.padding(16.dp, 10.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            AppIcon(R.drawable.cloud_off, size = 20)
            Spacer(Modifier.width(10.dp))
            AppText(
                stringResource(R.string.offline) + " · " + stringResource(R.string.as_of, words().moment(asOf, today)),
                style = MaterialTheme.typography.bodyMedium.copy(fontWeight = FontWeight.Medium),
            )
        }
    }

/** A line above the list of Today: "2 reminders may not have arrived". It opens the status. */
@Composable
fun NoticeLine(text: String, onClick: (() -> Unit)?, modifier: Modifier = Modifier) = Row(
    modifier.fillMaxWidth()
        .then(if (onClick == null) Modifier else Modifier.clickable(onClick = onClick))
        .heightIn(min = 48.dp).padding(16.dp, 8.dp)
        .semantics(mergeDescendants = true) {},
    verticalAlignment = Alignment.CenterVertically,
) {
    AppText(text, Modifier.weight(1f), MaterialTheme.typography.titleMedium)
    if (onClick != null) AppIcon(R.drawable.chevron_right, tint = MaterialTheme.colorScheme.onSurfaceVariant)
}

/** The title of a group of lines. */
@Composable
fun SectionTitle(text: String, modifier: Modifier = Modifier) = AppText(
    text, modifier.fillMaxWidth().padding(start = 16.dp, top = 20.dp, end = 16.dp, bottom = 6.dp).semantics { heading() },
    MaterialTheme.typography.labelLarge, MaterialTheme.colorScheme.onSurfaceVariant,
)

/** A word that opens another screen: "Connect again", "All details", "All 8 topics". */
@Composable
fun LinkRow(text: String, onClick: () -> Unit, modifier: Modifier = Modifier) = Row(
    modifier.clickable(onClick = onClick).heightIn(min = 48.dp).padding(horizontal = 16.dp),
    verticalAlignment = Alignment.CenterVertically,
) { LinkWords(text) }

@Composable
internal fun LinkWords(text: String) = Row(verticalAlignment = Alignment.CenterVertically) {
    AppText(
        text, Modifier.weight(1f, fill = false), MaterialTheme.typography.bodyLarge.copy(fontWeight = FontWeight.SemiBold),
        MaterialTheme.colorScheme.primary,
    )
    AppIcon(R.drawable.chevron_right, tint = MaterialTheme.colorScheme.primary)
}

@Composable
internal fun AppIcon(
    icon: Int,
    description: String? = null,
    size: Int = 24,
    tint: androidx.compose.ui.graphics.Color = androidx.compose.material3.LocalContentColor.current,
    modifier: Modifier = Modifier,
) = Icon(painterResource(icon), description, modifier.size(size.dp), tint)
