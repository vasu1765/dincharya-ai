package app.dincharya.ui.theme

import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Shapes
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.ui.unit.dp
import app.dincharya.ui.InLanguage
import app.dincharya.ui.Language

/** 12 for fields, the view switch and the selected day; 16 for the marked bar entry; 28 for sheets. */
private val DincharyaShapes = Shapes(
    extraSmall = RoundedCornerShape(12.dp),
    small = RoundedCornerShape(12.dp),
    medium = RoundedCornerShape(12.dp),
    large = RoundedCornerShape(16.dp),
    extraLarge = RoundedCornerShape(28.dp),
)

/** Colours, type, shapes and the language of all texts. Dynamic colour is off on purpose (DESIGN section 1). */
@Composable
fun DincharyaTheme(
    dark: Boolean = isSystemInDarkTheme(),
    language: Language = Language.ofPhone(),
    content: @Composable () -> Unit,
) = CompositionLocalProvider(LocalExtraColors provides if (dark) DarkExtra else LightExtra) {
    MaterialTheme(
        colorScheme = if (dark) DarkColors else LightColors,
        shapes = DincharyaShapes,
        typography = if (language == Language.Hindi) HindiType else LatinType,
    ) { InLanguage(language, content) }
}
