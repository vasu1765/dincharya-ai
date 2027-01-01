package app.dincharya.ui.theme

import androidx.compose.ui.text.ExperimentalTextApi
import androidx.compose.ui.text.font.Font
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontVariation
import androidx.compose.ui.text.font.FontWeight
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
