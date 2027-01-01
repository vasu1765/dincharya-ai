package app.dincharya.ui

import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.ui.Modifier
import androidx.compose.ui.test.junit4.v2.createComposeRule
import androidx.compose.ui.test.onRoot
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import app.dincharya.ui.theme.DincharyaTheme
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

/** Example: pictures. Both fonts, both scripts, light and dark, and the first screen in Hindi. */
@RunWith(RobolectricTestRunner::class)
class FontsScreenshotTest {
    @get:Rule
    val compose = createComposeRule()

    private fun fonts(dark: Boolean) = compose.setContent {
        DincharyaTheme(dark) {
            Surface {
                Column(Modifier.padding(16.dp)) {
                    Text("गुरुवार, 4 मार्च", style = MaterialTheme.typography.headlineLarge)
                    Text("Thursday, 4 March", style = MaterialTheme.typography.headlineLarge)
                    Text("कृष्ण एकादशी · सूर्योदय 6:42 AM", color = MaterialTheme.colorScheme.primary)
                    for (weight in listOf(FontWeight.Normal, FontWeight.Medium, FontWeight.SemiBold))
                        Text("श्रद्धा, ज्ञान, क्षेत्र, र्कि · Yoga ₹1,24,000", fontWeight = weight)
                }
            }
        }
    }

    @Test
    fun light() { fonts(false); compose.onRoot().assertPicture("fonts-light") }

    @Test
    fun dark() { fonts(true); compose.onRoot().assertPicture("fonts-dark") }

    @Test
    @Config(qualifiers = "+hi")
    fun firstScreenInHindi() {
        compose.setContent { DincharyaTheme { App() } }
        compose.onRoot().assertPicture("first-screen-hi")
    }
}
