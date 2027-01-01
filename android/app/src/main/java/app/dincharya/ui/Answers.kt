package app.dincharya.ui

import androidx.compose.runtime.Composable
import androidx.compose.runtime.State
import androidx.compose.runtime.key
import androidx.compose.runtime.remember
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import app.dincharya.core.IST
import app.dincharya.data.Loaded
import app.dincharya.data.Problem
import app.dincharya.ui.components.DataStatus
import app.dincharya.ui.components.ScreenState
import java.time.LocalDateTime
import java.time.OffsetDateTime
import kotlinx.coroutines.flow.Flow

// Between the data and the components: every screen shows an answer in the states of DESIGN section 3 with these.

/** Collects while the app is in front. [keys] are what the question depends on, such as the date. */
@Composable
fun <T> loaded(vararg keys: Any?, ask: () -> Flow<Loaded<T>>): State<Loaded<T>> {
    val answers = remember(*keys) { ask() }
    return key(answers) { answers.collectAsStateWithLifecycle(Loaded(loading = true)) }     // never the answer of the former question
}

fun OffsetDateTime.inIndia(): LocalDateTime = atZoneSameInstant(IST).toLocalDateTime()

/** No token, or one that the laptop does not accept: then the whole screen leads to the connection. */
val Problem?.needsToken get() = this == Problem.NotConnected || this == Problem.TokenRefused || this == Problem.BadAddress

/**
 * [notSaved] replaces the sentence "This was not saved on the phone…" where the screen knows a better one.
 * A screen with its own sentence for [Problem.NotFound] or [Problem.CalendarAway] looks at `problem` first; here they are "could not be read".
 */
fun <T : Any> Loaded<T>.screenState(notSaved: String? = null): ScreenState<T> = when {
    problem.needsToken -> ScreenState.NoToken
    data != null -> ScreenState.Ready(data, status())
    loading || problem == null -> ScreenState.Loading
    problem == Problem.NotReachable -> ScreenState.NotSaved(notSaved)
    else -> ScreenState.Unreadable
}

/** The lines above saved data: offline with its time, or an answer of the laptop that is no use. */
fun Loaded<*>.status() = DataStatus(
    loading = loading,
    offlineAsOf = asOf?.takeIf { problem == Problem.NotReachable }?.inIndia(),
    unreadable = problem != null && problem != Problem.NotReachable,
)
