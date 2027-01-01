package app.dincharya.data

import android.content.Context
import kotlinx.coroutines.flow.MutableStateFlow

class StoredPhoneChoices(context: Context) : PhoneChoices {
    private val saved = context.getSharedPreferences("phone", Context.MODE_PRIVATE)

    override val appearance =
        MutableStateFlow(Appearance.entries.find { it.name == saved.getString("appearance", null) } ?: Appearance.Phone)
    override val showAmounts = MutableStateFlow(saved.getBoolean("amounts", true))
    override val language = MutableStateFlow(Language.entries.find { it.name == saved.getString("language", null) })

    override fun setAppearance(value: Appearance) {
        saved.edit().putString("appearance", value.name).apply()
        appearance.value = value
    }

    override fun setShowAmounts(value: Boolean) {
        saved.edit().putBoolean("amounts", value).apply()
        showAmounts.value = value
    }

    override fun setLanguage(value: Language) {
        saved.edit().putString("language", value.name).apply()
        language.value = value
    }
}
