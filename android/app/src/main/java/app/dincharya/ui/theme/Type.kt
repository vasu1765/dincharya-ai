package app.dincharya.ui.theme

import androidx.compose.material3.Typography
import androidx.compose.ui.text.ExperimentalTextApi
import androidx.compose.ui.text.PlatformTextStyle
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.Font
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontVariation
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.LineHeightStyle
import androidx.compose.ui.unit.sp
import app.dincharya.R

/** Running text and titles of entries. Latin and Devanagari in one design. */
val Mukta = FontFamily(
    Font(R.font.mukta_regular, FontWeight.Normal),
    Font(R.font.mukta_medium, FontWeight.Medium),
    Font(R.font.mukta_semibold, FontWeight.SemiBold),
)

/** Dates and headings. One variable file; only SemiBold is used. */
@OptIn(ExperimentalTextApi::class)
val Anek = FontFamily(
    Font(
        R.font.anek_devanagari,
        FontWeight.SemiBold,
        variationSettings = FontVariation.Settings(FontVariation.weight(600), FontVariation.width(100f)),
    ),
)

private fun style(family: FontFamily, weight: FontWeight, size: Int, line: Int) = TextStyle(
    fontFamily = family,
    fontWeight = weight,
    fontSize = size.sp,
    lineHeight = line.sp,
    letterSpacing = 0.sp,
    platformStyle = PlatformTextStyle(includeFontPadding = false),
    lineHeightStyle = LineHeightStyle(LineHeightStyle.Alignment.Center, LineHeightStyle.Trim.None),
)

/** DESIGN section 6. Roles that no screen needs have the nearest of our styles, so that no other font appears. */
private fun type(largeLine: Int): Typography {
    val large = style(Anek, FontWeight.SemiBold, 34, largeLine)
    val screenTitle = style(Anek, FontWeight.SemiBold, 24, 32)
    val block = style(Anek, FontWeight.SemiBold, 20, 28)
    val entry = style(Mukta, FontWeight.Medium, 16, 24)
    val running = style(Mukta, FontWeight.Normal, 16, 24)
    val second = style(Mukta, FontWeight.Normal, 14, 20)
    val section = style(Mukta, FontWeight.SemiBold, 14, 20)
    val small = style(Mukta, FontWeight.Medium, 13, 20)
    return Typography(
        displayLarge = large, displayMedium = large, displaySmall = large,
        headlineLarge = large, headlineMedium = screenTitle, headlineSmall = screenTitle,
        titleLarge = block, titleMedium = entry, titleSmall = section,
        bodyLarge = running, bodyMedium = second, bodySmall = second,
        labelLarge = section, labelMedium = small, labelSmall = small,
    )
}

internal val LatinType = type(40)

/** Large Hindi needs the higher line: vowel signs above and below. */
internal val HindiType = type(46)
