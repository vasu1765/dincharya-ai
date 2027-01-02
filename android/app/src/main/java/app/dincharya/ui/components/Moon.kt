package app.dincharya.ui.components

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.material3.MaterialTheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Rect
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import app.dincharya.R
import app.dincharya.ui.theme.extra
import kotlin.math.abs
import kotlin.math.cos

/**
 * Where the edge between light and dark crosses the middle of the disc, from -1 (left) to 1 (right), for the middle of
 * a Tithi of 1 to 30. While the moon grows (1 to 15) the light lies right of it, afterwards left.
 */
internal fun moonEdge(tithi: Int): Float {
    require(tithi in 1..30) { "a Tithi is 1 to 30" }
    val edge = cos(Math.toRadians((tithi - 0.5) * 12)).toFloat()
    return if (tithi <= 15) edge else -edge
}

/** A sign for the Tithi, not a picture of the real moon. Silent for TalkBack: the name of the Tithi is always there. Sizes 16, 20, 36, 48. */
@Composable
fun MoonDisc(tithi: Int, modifier: Modifier = Modifier, size: Dp = 16.dp) {
    val dark = MaterialTheme.extra.moonDark
    val lit = MaterialTheme.extra.moonLit
    val edge = moonEdge(tithi)
    Canvas(modifier.size(size)) {
        val radius = this.size.minDimension / 2 * 10 / 11
        drawCircle(dark, radius)
        when (tithi) {
            15 -> drawCircle(lit, radius)
            30 -> Unit
            else -> drawPath(litShape(center, radius, edge, growing = tithi < 15), lit)
        }
        // the edge, so that a white crescent stands out from a light ground
        drawCircle(dark, radius, style = Stroke(radius * if (tithi % 15 == 0) 0.12f else 0.06f))
    }
}

private fun litShape(center: Offset, radius: Float, edge: Float, growing: Boolean) = Path().apply {
    val half = radius * abs(edge)
    moveTo(center.x, center.y - radius)
    arcTo(Rect(center, radius), -90f, if (growing) 180f else -180f, false)
    if (half < 0.01f) lineTo(center.x, center.y - radius)
    else arcTo(
        Rect(center.x - half, center.y - radius, center.x + half, center.y + radius),
        90f, if (edge > 0) -180f else 180f, false,
    )
    close()
}

/**
 * The sign, "Krishna Ekadashi at sunrise" and the lines below (the next Tithi, lunar month, place).
 * A null [tithi] is uncertain: no moon, and the sentence that says so. Never an estimate.
 */
@Composable
fun TithiRow(tithi: Int?, lines: List<String>, modifier: Modifier = Modifier, moon: Dp = 36.dp) = Row(
    modifier.fillMaxWidth().padding(start = 16.dp, top = 4.dp, end = 16.dp, bottom = 16.dp)
        .semantics(mergeDescendants = true) {},
    verticalAlignment = Alignment.CenterVertically,
) {
    if (tithi != null) {
        MoonDisc(tithi, size = moon)
        Spacer(Modifier.width(12.dp))
    }
    Column {
        AppText(
            if (tithi == null) stringResource(R.string.tithi_uncertain) else stringResource(R.string.at_sunrise, words().tithi(tithi)),
            style = MaterialTheme.typography.titleMedium,
        )
        for (line in lines) SecondLine(line)
    }
}

/** In place of [TithiRow] when the calculation is missing. The appointments stay. */
@Composable
fun PanchangMissing(modifier: Modifier = Modifier) =
    SecondLine(stringResource(R.string.panchang_missing), modifier.fillMaxWidth().padding(16.dp, 4.dp, 16.dp, 16.dp))
