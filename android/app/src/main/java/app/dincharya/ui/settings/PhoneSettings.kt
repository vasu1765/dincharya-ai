package app.dincharya.ui.settings

import android.content.Context
import androidx.annotation.StringRes
import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.res.stringResource
import app.dincharya.R
import app.dincharya.ui.Language
import app.dincharya.ui.components.ChoiceRows
import app.dincharya.ui.components.SettingTitle
import app.dincharya.ui.components.SwitchRow

enum class Appearance(@param:StringRes internal val label: Int) {
    Phone(R.string.follow_phone), Light(R.string.light), Dark(R.string.dark);

    @Composable
    fun isDark() = when (this) {
        Phone -> isSystemInDarkTheme()
        Light -> false
        Dark -> true
    }
}

/** What belongs to this phone only. A change counts at once, and the app keeps it. */
class PhoneSettings(context: Context) {
    private val saved = context.getSharedPreferences("phone", Context.MODE_PRIVATE)
    private var appearanceNow by mutableStateOf(Appearance.entries.find { it.name == saved.getString("appearance", null) } ?: Appearance.Phone)
    private var amountsNow by mutableStateOf(saved.getBoolean("amounts", true))
    private var languageNow by mutableStateOf(Language.of(saved.getString("language", null)))

    var appearance: Appearance
        get() = appearanceNow
        set(value) { appearanceNow = value; saved.edit().putString("appearance", value.name).apply() }

    /** "Show bill amounts": on at first. */
    var showAmounts: Boolean
        get() = amountsNow
        set(value) { amountsNow = value; saved.edit().putBoolean("amounts", value).apply() }

    /**
     * The language of the last answer of `/v1/settings`, so that the app starts in it. Null before the first connection:
     * then that of the phone. Whoever reads the settings sets it: `phone.language = Language.of(answer.language)`.
     */
    var language: Language?
        get() = languageNow
        set(value) { languageNow = value; saved.edit().putString("language", value?.code).apply() }
}

/** The two choices of "On this phone" in Settings. */
@Composable
fun PhoneSettingsRows(phone: PhoneSettings) {
    SettingTitle(stringResource(R.string.appearance))
    ChoiceRows(Appearance.entries.map { stringResource(it.label) }, phone.appearance.ordinal, { phone.appearance = Appearance.entries[it] })
    SwitchRow(stringResource(R.string.show_amounts), stringResource(R.string.show_amounts_note), phone.showAmounts, { phone.showAmounts = it })
}
