package app.dincharya.ui.components

import android.content.ClipData
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.ClipEntry
import androidx.compose.ui.platform.LocalClipboard
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import app.dincharya.R
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

/**
 * Stands where M12 to M16 put the real action: one sentence, and the command with Copy if there is exactly one to send.
 * Use it only where the owner would look for a button.
 */
@Composable
fun TelegramHint(sentence: String, modifier: Modifier = Modifier, command: String? = null) =
    Column(modifier.fillMaxWidth().padding(16.dp)) {
        SecondLine(sentence)
        if (command != null) CopyCommand(command, Modifier.padding(top = 10.dp))
    }

/** A sentence for Telegram exactly as it is, and Copy. With large text Copy stands below. */
@Composable
fun CopyCommand(command: String, modifier: Modifier = Modifier) {
    val frame = modifier.fillMaxWidth()
        .border(1.dp, MaterialTheme.colorScheme.outline, MaterialTheme.shapes.medium)
        .padding(start = 12.dp, top = 4.dp, end = 2.dp, bottom = 4.dp)
    if (largeText) Column(frame) {
        Command(command, Modifier.padding(top = 8.dp, end = 10.dp))
        Copy(command)
    } else Row(frame, verticalAlignment = Alignment.CenterVertically) {
        Command(command, Modifier.weight(1f).padding(vertical = 8.dp))
        Copy(command)
    }
}

@Composable
private fun Command(text: String, modifier: Modifier) = Text(text, modifier, style = MaterialTheme.typography.titleMedium)

@Composable
private fun Copy(text: String) {
    val clipboard = LocalClipboard.current
    val scope = rememberCoroutineScope()
    var copied by remember(text) { mutableStateOf(false) }
    LaunchedEffect(copied) { if (copied) { delay(3_000); copied = false } }
    Row(
        Modifier.clickable(role = Role.Button) {
            scope.launch { clipboard.setClipEntry(ClipEntry(ClipData.newPlainText("", text))); copied = true }
        }.heightIn(min = 48.dp).padding(horizontal = 8.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        AppIcon(if (copied) R.drawable.check else R.drawable.content_copy, size = 20, tint = MaterialTheme.colorScheme.primary)
        Spacer(Modifier.width(6.dp))
        AppText(
            stringResource(if (copied) R.string.copied else R.string.copy),
            style = MaterialTheme.typography.bodyLarge.copy(fontWeight = FontWeight.SemiBold),
            color = MaterialTheme.colorScheme.primary,
        )
    }
}
