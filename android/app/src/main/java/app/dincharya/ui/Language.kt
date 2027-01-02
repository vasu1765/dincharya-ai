package app.dincharya.ui

import android.content.res.Configuration
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.ReadOnlyComposable
import androidx.compose.runtime.remember
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalResources
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.intl.LocaleList
import java.util.Locale

/** The language saved with /settings. [voice] is the voice that TalkBack uses. */
enum class Language(internal val tag: String, internal val voice: String) {
    English("en-IN", "en-IN"),
    Hindi("hi-IN", "hi-IN"),
    Hinglish("hi-Latn-IN", "en-IN");

    companion object {
        /** Null for a language that this version does not know. */
        fun of(saved: app.dincharya.data.Language?): Language? = when (saved) {
            app.dincharya.data.Language.En -> English
            app.dincharya.data.Language.Hi -> Hindi
            app.dincharya.data.Language.Hinglish -> Hinglish
            app.dincharya.data.Language.Other, null -> null
        }

        /** Before the first connection: Hindi if the phone is Hindi, else English. */
        @Composable
        @ReadOnlyComposable
        fun ofPhone(): Language {
            val phone = LocalConfiguration.current.locales[0]
            return if (phone.language == "hi" && phone.script != "Latn") Hindi else English
        }
    }
}

internal val LocalLanguage = staticCompositionLocalOf { Language.English }

/** All texts inside come from the resources of this language. The context stays that of the activity. */
@Composable
internal fun InLanguage(language: Language, content: @Composable () -> Unit) {
    val context = LocalContext.current
    val phone = LocalConfiguration.current
    val configuration = remember(phone, language) {
        Configuration(phone).apply { setLocale(Locale.forLanguageTag(language.tag)) }
    }
    val resources = remember(context, configuration) { context.createConfigurationContext(configuration).resources }
    CompositionLocalProvider(
        LocalConfiguration provides configuration,
        LocalResources provides resources,
        LocalLanguage provides language,
        content = content,
    )
}

/** A text of the app with its language mark for TalkBack. */
internal fun String.inVoice(language: Language) =
    AnnotatedString(this, SpanStyle(localeList = LocaleList(language.voice)))
