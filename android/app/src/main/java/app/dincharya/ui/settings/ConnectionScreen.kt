package app.dincharya.ui.settings

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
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
import app.dincharya.change.changes
import app.dincharya.data.AppData
import app.dincharya.data.ConnectionState
import app.dincharya.data.DatabaseState
import app.dincharya.data.Health
import app.dincharya.data.LinkState
import app.dincharya.data.Loaded
import app.dincharya.data.Problem
import app.dincharya.ui.Navigator
import app.dincharya.ui.areas.Scrolling
import app.dincharya.ui.components.ActionRow
import app.dincharya.ui.components.AppText
import app.dincharya.ui.components.FactRow
import app.dincharya.ui.components.LinkRow
import app.dincharya.ui.components.PartTopBar
import app.dincharya.ui.components.ProgressLine
import app.dincharya.ui.components.SecondLine
import app.dincharya.ui.components.SectionTitle
import app.dincharya.ui.components.rememberNow
import app.dincharya.ui.components.words
import app.dincharya.ui.inIndia
import kotlinx.coroutines.NonCancellable
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

/** Address and token. A saved token is never shown again; an empty field keeps it. */
@Composable
fun ConnectionScreen(data: AppData, nav: Navigator) = Column {
    PartTopBar(stringResource(R.string.settings_connection), onBack = nav::back)
    val state by data.connections.state.collectAsStateWithLifecycle()
    state?.let { Scrolling { State(data, it.hasToken); Steps(); Typed(data, it) } }
}

/** What the last attempt found, in words that say what the owner could do. */
@Composable
private fun State(data: AppData, hasToken: Boolean) {
    val link by data.connections.link.collectAsStateWithLifecycle()
    if (!hasToken) return AppText(stringResource(R.string.no_token), Modifier.padding(16.dp, 8.dp))
    val words = when (link.state) {
        LinkState.NotSet -> R.string.no_token
        LinkState.Trying -> R.string.link_trying
        LinkState.Connected -> R.string.connected
        LinkState.PhoneOffline -> R.string.link_phone_offline
        LinkState.LaptopAway -> R.string.link_laptop_away
        LinkState.ServiceAway -> R.string.link_service_away
        LinkState.CertificateRefused -> R.string.link_certificate
        LinkState.TokenRefused -> R.string.settings_problem_token
        LinkState.DatabaseAway -> R.string.settings_problem_database
        LinkState.NotReady -> R.string.settings_problem_not_ready
    }
    Column(Modifier.fillMaxWidth().semantics(mergeDescendants = true) { liveRegion = LiveRegionMode.Polite }.padding(16.dp, 8.dp)) {
        AppText(stringResource(words), style = MaterialTheme.typography.titleMedium)
        if (link.state.mayReturn) SecondLine(stringResource(R.string.link_tries))
    }
    val today = rememberNow(data.clock).toLocalDate()
    if (link.state != LinkState.Connected || link.lastGood != null) FactRow(stringResource(R.string.settings_last_read), link.lastGood?.let { words().moment(it.inIndia(), today) } ?: stringResource(R.string.settings_not_yet))
    LinkRow(stringResource(R.string.link_check_now), data.repository::refresh)
}

@Composable
private fun Steps() {
    SectionTitle(stringResource(R.string.pair_how))
    for (step in listOf(R.string.pair_step_laptop, R.string.pair_step_camera, R.string.pair_step_connect)) AppText(stringResource(step), Modifier.padding(16.dp, 4.dp))
}

/** The other way: by hand. */
@Composable
private fun Typed(data: AppData, state: ConnectionState) {
    var open by rememberSaveable { mutableStateOf(false) }
    if (!open) LinkRow(stringResource(R.string.pair_typed), { open = true }, Modifier.padding(top = 8.dp)) else Entry(data, state)
    if (state.hasToken) ForgetToken(data)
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
private fun ForgetToken(data: AppData) {
    val scope = rememberCoroutineScope()
    val reminders by changes(data).reminders.state.collectAsStateWithLifecycle()
    var asks by rememberSaveable { mutableStateOf(false) }
    var works by remember { mutableStateOf(false) }                      // some seconds: the laptop hears it first
    val title = stringResource(R.string.settings_forget)
    if (works) return Column(Modifier.padding(16.dp).semantics { liveRegion = LiveRegionMode.Polite }) { ProgressLine(); AppText(stringResource(R.string.forgetting), Modifier.padding(top = 8.dp)) }
    ActionRow(title, stringResource(R.string.settings_forget_note), { asks = true }, Modifier.padding(top = 16.dp))
    if (asks) AskFirst(
        title, listOfNotNull(stringResource(R.string.settings_forget_question), reminders.unsent.size.takeIf { it > 0 }?.let { stringResource(R.string.forget_unsent, it) }).joinToString("\n\n"), stringResource(R.string.settings_forget_do),
        onNo = { asks = false }, onYes = {
            asks = false
            works = true
            scope.launch { withContext(NonCancellable) { data.connections.forgetToken() }; works = false }          // also when the page is left
        },
    )
}
