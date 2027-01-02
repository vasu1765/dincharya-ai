package app.dincharya.change

import android.content.Context
import android.content.SharedPreferences
import androidx.compose.runtime.Composable
import androidx.compose.runtime.ReadOnlyComposable
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.ui.platform.LocalContext
import app.dincharya.data.Problem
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
    val actions: Actions,
    val unfinished: Unfinished,
    val reminders: PhoneReminders = NoPhoneReminders,
    private val scope: CoroutineScope = CoroutineScope(SupervisorJob() + Dispatchers.Default),
) {
    internal fun inBackground(work: suspend Actions.() -> Unit) { scope.launch { actions.work() } }

    /** After each confirmed change the phone fetches its reminders again. */
    internal fun saved() = reminders.refresh()

    companion object {
        @Volatile
        private var only: Changes? = null

        fun of(context: Context): Changes = only ?: synchronized(this) {
            only ?: context.applicationContext.let { app ->
                Changes(NoActions, Unfinished(app.getSharedPreferences("changes", Context.MODE_PRIVATE))).also { only = it }
            }
        }
    }
}

/** Until the common call of package C is here. */
private object NoActions : Actions {
    override suspend fun send(action: Action) = Look.NotHandedIn(Problem.NotReachable)
    override suspend fun look(id: String) = Look.Unsure
}

val LocalChanges = staticCompositionLocalOf<Changes?> { null }

@Composable
@ReadOnlyComposable
internal fun changes(): Changes = LocalChanges.current ?: Changes.of(LocalContext.current)

/** Changes that were handed in and whose result this phone has not seen: it keeps them when the app is closed. */
class Unfinished(private val store: SharedPreferences) {
    @Serializable
    data class One(val id: String, val title: String)

    private val all = MutableStateFlow(store.all.values.mapNotNull { text ->
        runCatching { apiJson.decodeFromString(One.serializer(), text as String) }.getOrNull()
    })
    val list: StateFlow<List<One>> = all

    internal fun add(action: Action, title: String) {
        val one = One(action.id, title)
        store.edit().putString(one.id, apiJson.encodeToString(One.serializer(), one)).apply()
        all.value = all.value.filter { it.id != one.id } + one
    }

    fun remove(id: String) {
        store.edit().remove(id).apply()
        all.value = all.value.filter { it.id != id }
    }
}
