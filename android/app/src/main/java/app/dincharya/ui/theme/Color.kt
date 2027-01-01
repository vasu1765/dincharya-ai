package app.dincharya.ui.theme

import androidx.compose.material3.ColorScheme
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.Immutable
import androidx.compose.runtime.ReadOnlyComposable
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.ui.graphics.Color

/** The colours that Material 3 has no role for: DESIGN section 6. */
@Immutable
data class ExtraColors(
    val night: Color,
    val sun: Color,
    val learning: Color,
    val routines: Color,
    val bills: Color,
    val reflection: Color,
    val notice: Color,
    val onNotice: Color,
    val moonLit: Color,
    val moonDark: Color,
)

internal val LightColors = scheme(
    lightColorScheme(),
    ground = Color(0xFFF4F6F4), container = Color(0xFFE7ECEA), text = Color(0xFF14211F), second = Color(0xFF4A5A57),
    edge = Color(0xFF6F7F7B), divider = Color(0xFFCBD5D1), main = Color(0xFF0B5B60), onMain = Color(0xFFFFFFFF),
    selected = Color(0xFFCDE7E6), onSelected = Color(0xFF06363A), error = Color(0xFFA9291F),
)
internal val DarkColors = scheme(
    darkColorScheme(),
    ground = Color(0xFF101817), container = Color(0xFF1C2725), text = Color(0xFFE2EAE7), second = Color(0xFFA9B8B4),
    edge = Color(0xFF83938F), divider = Color(0xFF34413F), main = Color(0xFF7FD0CF), onMain = Color(0xFF00373A),
    selected = Color(0xFF134E52), onSelected = Color(0xFFCDE7E6), error = Color(0xFFFFB4A9),
)
internal val LightExtra = ExtraColors(
    night = Color(0xFFE2E7F0), sun = Color(0xFF865800), learning = Color(0xFF43509E), routines = Color(0xFF3F6B22),
    bills = Color(0xFF8F4A12), reflection = Color(0xFF7D3F70), notice = Color(0xFFF5E7C3), onNotice = Color(0xFF4A3600),
    moonLit = Color(0xFFFFFFFF), moonDark = Color(0xFF3B5054),
)
internal val DarkExtra = ExtraColors(
    night = Color(0xFF0A0F1A), sun = Color(0xFFF0B840), learning = Color(0xFFB4BFFF), routines = Color(0xFFA8D585),
    bills = Color(0xFFF2B583), reflection = Color(0xFFEDB2DE), notice = Color(0xFF40330F), onNotice = Color(0xFFF3E0AE),
    moonLit = Color(0xFFEFE9D2), moonDark = Color(0xFF33444A),
)

internal val LocalExtraColors = staticCompositionLocalOf { LightExtra }

/** `MaterialTheme.extra.night` and the others, beside `MaterialTheme.colorScheme`. */
val MaterialTheme.extra: ExtraColors
    @Composable @ReadOnlyComposable get() = LocalExtraColors.current

/** Every role gets one of our values, so no colour of the library appears by accident. */
private fun scheme(
    base: ColorScheme, ground: Color, container: Color, text: Color, second: Color, edge: Color, divider: Color,
    main: Color, onMain: Color, selected: Color, onSelected: Color, error: Color,
) = base.copy(
    primary = main, onPrimary = onMain, primaryContainer = selected, onPrimaryContainer = onSelected, inversePrimary = selected,
    secondary = main, onSecondary = onMain, secondaryContainer = selected, onSecondaryContainer = onSelected,
    tertiary = main, onTertiary = onMain, tertiaryContainer = selected, onTertiaryContainer = onSelected,
    background = ground, onBackground = text, surface = ground, onSurface = text,
    surfaceVariant = container, onSurfaceVariant = second, surfaceTint = Color.Transparent,
    surfaceBright = ground, surfaceDim = ground, surfaceContainerLowest = ground, surfaceContainerLow = ground,
    surfaceContainer = container, surfaceContainerHigh = container, surfaceContainerHighest = container,
    inverseSurface = text, inverseOnSurface = ground, outline = edge, outlineVariant = divider,
    error = error, onError = ground, errorContainer = container, onErrorContainer = error,
)
