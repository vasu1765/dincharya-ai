package app.dincharya.ui.settings

import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.ui.res.stringResource
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import app.dincharya.R
import app.dincharya.data.Appearance
import app.dincharya.data.PhoneChoices
import app.dincharya.ui.components.ChoiceRows
import app.dincharya.ui.components.SettingTitle
import app.dincharya.ui.components.SwitchRow

@Composable
fun Appearance.isDark() = when (this) {
    Appearance.Phone -> isSystemInDarkTheme()
    Appearance.Light -> false
    Appearance.Dark -> true
}

private val Appearance.label get() = when (this) {
    Appearance.Phone -> R.string.follow_phone
    Appearance.Light -> R.string.light
    Appearance.Dark -> R.string.dark
}

/** The two choices of "On this phone" in Settings. */
@Composable
fun PhoneSettingsRows(choices: PhoneChoices) {
    val appearance by choices.appearance.collectAsStateWithLifecycle()
    val showAmounts by choices.showAmounts.collectAsStateWithLifecycle()
    SettingTitle(stringResource(R.string.appearance))
    ChoiceRows(Appearance.entries.map { stringResource(it.label) }, appearance.ordinal, { choices.setAppearance(Appearance.entries[it]) })
    SwitchRow(stringResource(R.string.show_amounts), stringResource(R.string.show_amounts_note), showAmounts, choices::setShowAmounts)
}
