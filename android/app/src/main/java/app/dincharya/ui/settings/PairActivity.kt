package app.dincharya.ui.settings

import android.content.Intent
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Surface
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import app.dincharya.MainActivity
import app.dincharya.R
import app.dincharya.data.AppData
import app.dincharya.data.Connections
import app.dincharya.data.Pairing
import app.dincharya.data.Problem
import app.dincharya.data.pairingOf
import app.dincharya.ui.Language
import app.dincharya.ui.components.AppText
import app.dincharya.ui.components.ProgressLine
import app.dincharya.ui.theme.DincharyaTheme
import kotlinx.coroutines.launch

/** Opened by the camera with the picture of `personal-api.py pair`. Any web page could send such a link, so it asks first. */
class PairActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        val pairing = pairingOf(intent.dataString)
        val data = AppData.of(this)
        setContent {
            DincharyaTheme(data.choices.appearance.value.isDark(), Language.of(data.choices.language.value) ?: Language.ofPhone()) {
                Surface(Modifier.fillMaxSize()) {
                    PairScreen(data.connections, pairing, onNo = ::finish) {
                        startActivity(Intent(this, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP))
                        finish()
                    }
                }
            }
        }
    }
}

/** The former connection stays until the new one has answered. */
@OptIn(ExperimentalLayoutApi::class)
@Composable
internal fun PairScreen(connections: Connections, pairing: Pairing?, onNo: () -> Unit, onConnected: () -> Unit) {
    val scope = rememberCoroutineScope()
    var busy by remember { mutableStateOf(false) }
    var problem by remember { mutableStateOf<Problem?>(null) }

    fun connect(new: Pairing) {
        busy = true
        problem = null
        scope.launch {
            problem = connections.test(new.address, new.token).problem ?: connections.connect(new.address, new.token)
            busy = false
            if (problem == null) onConnected()
        }
    }

    Column(Modifier.safeDrawingPadding().verticalScroll(rememberScrollState()).padding(16.dp, 24.dp), Arrangement.spacedBy(16.dp)) {
        AppText(stringResource(R.string.pair_title), Modifier.semantics { heading() }, MaterialTheme.typography.headlineSmall)
        if (pairing == null) AppText(stringResource(R.string.pair_bad))
        else {
            AppText(pairing.address, style = MaterialTheme.typography.titleMedium)
            AppText(stringResource(R.string.pair_note))
        }
        if (busy) ProgressLine()
        problem?.let { AppText(it.inWords(), Modifier.semantics { liveRegion = LiveRegionMode.Polite }) }
        FlowRow(horizontalArrangement = Arrangement.spacedBy(12.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            OutlinedButton(onNo, Modifier.heightIn(min = 48.dp), shape = MaterialTheme.shapes.medium) {
                AppText(stringResource(R.string.pair_no), style = MaterialTheme.typography.labelLarge)
            }
            if (pairing != null) Button({ connect(pairing) }, Modifier.heightIn(min = 48.dp), enabled = !busy, shape = MaterialTheme.shapes.medium) {
                AppText(stringResource(R.string.pair_yes), style = MaterialTheme.typography.labelLarge)
            }
        }
    }
}
