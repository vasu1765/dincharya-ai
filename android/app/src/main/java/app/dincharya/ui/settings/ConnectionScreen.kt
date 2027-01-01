package app.dincharya.ui.settings

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.text.input.VisualTransformation
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import app.dincharya.R
import app.dincharya.data.AppData
import app.dincharya.data.ConnectionState
import app.dincharya.data.DatabaseState
import app.dincharya.data.Health
import app.dincharya.data.Loaded
import app.dincharya.data.Problem
import app.dincharya.ui.Navigator
import app.dincharya.ui.areas.Scrolling
import app.dincharya.ui.components.ActionRow
import app.dincharya.ui.components.AppText
import app.dincharya.ui.components.FactRow
import app.dincharya.ui.components.PartTopBar
import app.dincharya.ui.components.ProgressLine
import app.dincharya.ui.components.SecondLine
import kotlinx.coroutines.launch

/** Address and token. A saved token is never shown again; an empty field keeps it. */
@Composable
fun ConnectionScreen(data: AppData, nav: Navigator) = androidx.compose.foundation.layout.Column {
    PartTopBar(stringResource(R.string.settings_connection), onBack = nav::back)
    val state by data.connections.state.collectAsStateWithLifecycle()
    state?.let { Scrolling { Entry(data, it) } }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun Entry(data: AppData, state: ConnectionState) {
    val scope = rememberCoroutineScope()
    var address by rememberSaveable { mutableStateOf(state.address) }
    var token by remember { mutableStateOf("") }                        // never in the saved state of Android
    var busy by remember { mutableStateOf(false) }
    var result by remember { mutableStateOf<Result?>(null) }

    fun work(save: Boolean) {
        busy = true
        result = null
        scope.launch {
            val refused = if (save) data.connections.connect(address, token) else null
            val saved = save && refused == null
            if (saved) token = ""
            result = Result(saved, refused?.let { Loaded(problem = it) } ?: data.connections.test(address, token))
            busy = false
        }
    }

    if (busy) ProgressLine()
    FactRow(stringResource(R.string.settings_token), stringResource(if (state.hasToken) R.string.settings_token_saved else R.string.settings_token_missing))
    Field(address, { address = it; result = null }, stringResource(R.string.settings_address), KeyboardType.Uri)
    Field(
        token, { token = it; result = null }, stringResource(if (state.hasToken) R.string.settings_new_token else R.string.settings_token),
        KeyboardType.Password, PasswordVisualTransformation(),
    )
    SecondLine(stringResource(R.string.settings_token_note), Modifier.padding(16.dp, 4.dp))
    FlowRow(Modifier.fillMaxWidth().padding(16.dp, 12.dp), Arrangement.spacedBy(12.dp), Arrangement.spacedBy(8.dp)) {
        OutlinedButton(
            { work(save = false) }, Modifier.heightIn(min = 48.dp), enabled = !busy, shape = MaterialTheme.shapes.medium,
            colors = ButtonDefaults.outlinedButtonColors(contentColor = MaterialTheme.colorScheme.primary),
            border = BorderStroke(1.dp, MaterialTheme.colorScheme.outline),
        ) {
            AppText(stringResource(R.string.settings_test), style = MaterialTheme.typography.labelLarge)
        }
        Button({ work(save = true) }, Modifier.heightIn(min = 48.dp), enabled = !busy, shape = MaterialTheme.shapes.medium) {
            AppText(stringResource(R.string.settings_save), style = MaterialTheme.typography.labelLarge)
        }
    }
    result?.let { AppText(it.inWords(), Modifier.padding(16.dp, 4.dp).semantics { liveRegion = LiveRegionMode.Polite }) }
    if (state.hasToken && !busy) ForgetToken { scope.launch { data.connections.forgetToken(); token = ""; result = null } }
}

private class Result(val saved: Boolean, val answer: Loaded<Health>) {
    @Composable
    fun inWords(): String {
        val outcome = when {
            answer.problem != null -> answer.problem.inWords()
            answer.data?.database == DatabaseState.Unavailable -> Problem.DatabaseAway.inWords()
            answer.data?.database == DatabaseState.NotReady -> Problem.NotReady.inWords()
            else -> stringResource(R.string.settings_test_good)
        }
        return if (saved) stringResource(R.string.settings_saved) + " " + outcome else outcome
    }
}

@Composable
private fun Field(
    value: String, onChange: (String) -> Unit, label: String, keyboard: KeyboardType, shown: VisualTransformation = VisualTransformation.None,
) = OutlinedTextField(
    value, onChange, Modifier.fillMaxWidth().padding(16.dp, 8.dp),
    label = { AppText(label) }, singleLine = true, visualTransformation = shown, shape = MaterialTheme.shapes.medium,
    keyboardOptions = KeyboardOptions(autoCorrectEnabled = false, keyboardType = keyboard),
)

@Composable
private fun ForgetToken(onForget: () -> Unit) {
    var asks by rememberSaveable { mutableStateOf(false) }
    val title = stringResource(R.string.settings_forget)
    ActionRow(title, stringResource(R.string.settings_forget_note), { asks = true }, Modifier.padding(top = 16.dp))
    if (asks) AskFirst(
        title, stringResource(R.string.settings_forget_question), stringResource(R.string.settings_forget_do),
        onNo = { asks = false }, onYes = { asks = false; onForget() },
    )
}
