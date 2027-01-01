package app.dincharya.ui.theme

import androidx.compose.material3.ColorScheme
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.luminance
import org.junit.Assert.assertTrue
import org.junit.Test

/** DESIGN section 6: text at least 4.5, signs and lines at least 3, on the ground and on the night colour. */
class ContrastTest {
    private fun contrast(a: Color, b: Color): Double {
        val (light, dark) = listOf(a.luminance(), b.luminance()).sortedDescending()
        return (light + 0.05) / (dark + 0.05)
    }

    private fun check(name: String, over: Color, ground: Color, least: Double) =
        contrast(over, ground).let { assertTrue("$name has only %.2f".format(it), it >= least) }

    private fun check(mode: String, scheme: ColorScheme, extra: ExtraColors) {
        val texts = with(extra) {
            listOf(
                "text" to scheme.onSurface, "second text" to scheme.onSurfaceVariant, "main" to scheme.primary, "error" to scheme.error,
                "learning" to learning, "routines" to routines, "bills" to bills, "reflection" to reflection, "sun" to sun,
            )
        }
        for ((name, color) in texts) {
            check("$mode $name on ground", color, scheme.surface, 4.5)
            check("$mode $name on night", color, extra.night, 4.5)
        }
        check("$mode edge on ground", scheme.outline, scheme.surface, 3.0)
        check("$mode edge on night", scheme.outline, extra.night, 3.0)
        check("$mode text on the bar", scheme.onSurfaceVariant, scheme.surfaceContainer, 4.5)
        check("$mode text on main", scheme.onPrimary, scheme.primary, 4.5)
        check("$mode selected", scheme.onPrimaryContainer, scheme.primaryContainer, 4.5)
        check("$mode offline line", extra.onNotice, extra.notice, 4.5)
    }

    @Test fun light() = check("light", LightColors, LightExtra)
    @Test fun dark() = check("dark", DarkColors, DarkExtra)
}
