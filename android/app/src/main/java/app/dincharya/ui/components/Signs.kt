package app.dincharya.ui.components

import android.content.Context
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.rotate
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.stateDescription
import androidx.compose.ui.unit.dp
import app.dincharya.R

/** What moon, dots and diamond of the month mean. Open until the owner closes it; the phone remembers that. */
@Composable
fun Signs(modifier: Modifier = Modifier) {
    val kept = LocalContext.current.run { remember(this) { getSharedPreferences("signs", Context.MODE_PRIVATE) } }
    var open by remember { mutableStateOf(!kept.getBoolean("closed", false)) }
    val state = stringResource(if (open) R.string.opened else R.string.folded)
    Column(modifier.fillMaxWidth()) {
        Row(
            Modifier.fillMaxWidth().clickable { open = !open; kept.edit().putBoolean("closed", !open).apply() }
                .heightIn(min = 48.dp).padding(16.dp, 8.dp).semantics(mergeDescendants = true) { stateDescription = state },
            verticalAlignment = Alignment.CenterVertically,
        ) {
            SecondLine(stringResource(R.string.signs_title), Modifier.weight(1f))
            AppIcon(R.drawable.chevron_right, modifier = Modifier.rotate(if (open) -90f else 90f))
        }
        if (open) for (text in listOf(R.string.signs_moon, R.string.signs_dots, R.string.signs_festival))
            SecondLine(stringResource(text), Modifier.padding(16.dp, 2.dp))
    }
}
