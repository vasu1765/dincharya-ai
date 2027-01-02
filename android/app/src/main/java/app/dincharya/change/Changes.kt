package app.dincharya.change

import android.content.Context
import android.content.SharedPreferences
import androidx.compose.runtime.Composable
import androidx.compose.runtime.ReadOnlyComposable
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.ui.platform.LocalContext
import app.dincharya.data.Action
import app.dincharya.data.AppData
import app.dincharya.data.Calls
import app.dincharya.data.apiJson
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.launch
import kotlinx.serialization.Serializable

/** What the pages that change something get from outside. Tests put a fake into [LocalChanges]. */
class Changes(
    val calls: Calls,
    val unfinished: Unfinished,
    val reminders: PhoneReminders = NoPhoneReminders,
    private val scope: CoroutineScope = CoroutineScope(SupervisorJob() + Dispatchers.Default),
) {
    internal fun inBackground(work: suspend Calls.() -> Unit) { scope.launch { calls.work() } }

    /** The action that made the check of a question in the Assistant. It lives as long as the conversation: with the app. */
    internal val checks = mutableMapOf<Long, String>()

    /** After each confirmed change the phone fetches its reminders again. */
    internal fun saved() = reminders.refresh()

    companion object {
        @Volatile
        private var only: Changes? = null

        /** The one of this process, beside the one [AppData]. */
        fun of(context: Context, data: AppData, reminders: () -> PhoneReminders = { NoPhoneReminders }): Changes = only?.takeIf { it.calls === data.calls } ?: synchronized(this) {
            Changes(data.calls, Unfinished(context.applicationContext.getSharedPreferences("changes", Context.MODE_PRIVATE)), reminders()).also { only = it }
        }
    }
}

val LocalChanges = staticCompositionLocalOf<Changes?> { null }

@Composable
@ReadOnlyComposable
internal fun changes(data: AppData): Changes = LocalChanges.current ?: Changes.of(LocalContext.current, data)

/** Changes that were handed in and whose result this phone has not seen: it keeps them when the app is closed. */
class Unfinished(private val store: SharedPreferences) {
    @Serializable
    data class One(val id: String, val title: String)

    private val all = MutableStateFlow(store.all.values.mapNotNull { text ->
        runCatching { apiJson.decodeFromString(One.serializer(), text as String) }.getOrNull()
    })
    val list: StateFlow<List<One>> = all

    internal fun add(action: Action, title: String): Boolean {
        val one = One(action.id, title)
        // Recovery must survive a process death immediately after the POST.
        if (!store.edit().putString(one.id, apiJson.encodeToString(One.serializer(), one)).commit()) return false
        all.value = all.value.filter { it.id != one.id } + one
        return true
    }

    fun remove(id: String) {
        store.edit().remove(id).apply()
        all.value = all.value.filter { it.id != id }
    }
}
