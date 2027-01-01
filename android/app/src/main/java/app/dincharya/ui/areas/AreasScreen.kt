package app.dincharya.ui.areas

import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import app.dincharya.R
import app.dincharya.data.AppData
import app.dincharya.ui.Navigator
import app.dincharya.ui.Routes
import app.dincharya.ui.components.AppText
import app.dincharya.ui.components.LinkRow
import app.dincharya.ui.components.Part
import app.dincharya.ui.components.PartRow
import app.dincharya.ui.components.PartTopBar
import app.dincharya.ui.components.RowDivider
import app.dincharya.ui.components.Screen
import app.dincharya.ui.components.rememberNow
import app.dincharya.ui.loaded
import app.dincharya.ui.screenState

/** Four parts, each with one fact as on Today. */
@Composable
fun AreasScreen(data: AppData, nav: Navigator) {
    val answer by loaded(data) { data.repository.today() }
    val today = rememberNow(data.clock).toLocalDate()
    Screen(
        { PartTopBar(stringResource(R.string.areas)) }, answer.screenState(), today,
        onRefresh = data.repository::refresh, onConnect = { nav.open(Routes.CONNECTION) },
    ) { day ->
        Scrolling {
            for (part in Part.entries) {
                PartRow(part, day.facts(part, today).ifEmpty { listOf(stringResource(R.string.areas_off)) }, { nav.open(part.route) })
                RowDivider()
            }
        }
    }
}

/** The content of a screen that is short enough to be made at once. */
@Composable
internal fun Scrolling(content: @Composable () -> Unit) =
    Column(Modifier.fillMaxWidth().verticalScroll(rememberScrollState()).padding(bottom = 24.dp)) { content() }

/** The goal or routine of this address no longer exists. */
@Composable
internal fun Gone(sentence: String, back: String, onBack: () -> Unit) = Scrolling {
    AppText(sentence, Modifier.padding(16.dp, 24.dp))
    LinkRow(back, onBack)
}
