package app.dincharya.ui.theme

import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Typography
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.sp

// A start for package A2: the values of DESIGN section 6 that the first screen needs.
private val Light = lightColorScheme(
    primary = Color(0xFF0B5B60), onPrimary = Color.White,
    background = Color(0xFFF4F6F4), onBackground = Color(0xFF14211F),
    surface = Color(0xFFF4F6F4), onSurface = Color(0xFF14211F), onSurfaceVariant = Color(0xFF4A5A57),
    surfaceContainer = Color(0xFFE7ECEA),
)
private val Dark = darkColorScheme(
    primary = Color(0xFF7FD0CF), onPrimary = Color(0xFF00373A),
    background = Color(0xFF101817), onBackground = Color(0xFFE2EAE7),
    surface = Color(0xFF101817), onSurface = Color(0xFFE2EAE7), onSurfaceVariant = Color(0xFFA9B8B4),
    surfaceContainer = Color(0xFF1C2725),
)
private val Type = Typography(
    headlineLarge = TextStyle(fontFamily = Anek, fontWeight = FontWeight.SemiBold, fontSize = 34.sp, lineHeight = 46.sp),
    titleMedium = TextStyle(fontFamily = Mukta, fontWeight = FontWeight.Medium, fontSize = 16.sp, lineHeight = 24.sp),
    bodyLarge = TextStyle(fontFamily = Mukta, fontSize = 16.sp, lineHeight = 24.sp),
    labelMedium = TextStyle(fontFamily = Mukta, fontWeight = FontWeight.Medium, fontSize = 13.sp, lineHeight = 20.sp),
)

@Composable
fun DincharyaTheme(dark: Boolean = isSystemInDarkTheme(), content: @Composable () -> Unit) =
    MaterialTheme(colorScheme = if (dark) Dark else Light, typography = Type, content = content)
