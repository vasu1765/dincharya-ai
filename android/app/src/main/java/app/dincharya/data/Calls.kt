package app.dincharya.data

import kotlinx.serialization.KSerializer
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.JsonObject

/**
 * The laptop without a screen: for changes (docs/engineering/m12/WRITES.md) and for reminders (NOTIFY.md). A receiver takes
 * `AppData.of(context).calls`. Nothing here repeats an action, keeps it for later or invents its UUID: the caller makes the UUID once
 * for each tap, keeps it until [Sent.Answered] says done or refused, and uses the same one whenever it asks or sends again.
 */
interface Calls {
    /** Reads `v1/path`, such as `reminders?phone=…`, and keeps no copy. */
    suspend fun <T> get(path: String, kind: KSerializer<T>, limitMillis: Long = 10_000): Loaded<T>

    /** POST /v1/actions, once. The laptop may answer [ActionState.Waiting]. */
    suspend fun send(action: Action, limitMillis: Long = 10_000): Sent

    /** GET /v1/actions/{id}. [Sent.NotSent] with [Problem.NotFound]: the laptop never got it, so the same action may be sent again. */
    suspend fun look(id: String, limitMillis: Long = 10_000): Sent

    /**
     * For a screen: [send], and then [look] each second until it is done or refused, at most [patienceMillis].
     * [Sent.Unknown] at the end: say that it is not known whether it was saved, and ask again with [look]; it may have happened.
     */
    suspend fun perform(action: Action, patienceMillis: Long = 75_000): Sent
}

/** What the app wants to have done. [id] is a random UUID, made once for each tap. */
@Serializable
class Action(val id: String, val kind: String, val fields: JsonObject)

@Serializable(with = ActionStates::class)
enum class ActionState { Done, Refused, Waiting, Other }
object ActionStates : Codes<ActionState>("ActionState", ActionState.entries, ActionState.Other)

/** `result` and `refusal.preview` as they came; `result["type"]` says what it is. */
@Serializable
data class ActionAnswer(
    val id: String,
    val kind: String,
    val state: ActionState,
    val result: JsonObject? = null,
    val refusal: Refusal? = null,
    val closed: String? = null,
)

@Serializable
data class Refusal(val code: String, val message: String, val preview: JsonObject? = null)

sealed interface Sent {
    /** The laptop has it. [ActionState.Waiting] is not a failure. */
    data class Answered(val answer: ActionAnswer) : Sent

    /** Nothing was handed in and nothing will happen. [code] and [message] are those of the laptop, if it gave any. */
    data class NotSent(val problem: Problem, val code: String? = null, val message: String? = null) : Sent

    /** The connection was lost on the way: it may or may not be there. Only [Calls.look] with the same id knows. */
    data class Unknown(val problem: Problem) : Sent
}

/** For tests and previews without a laptop. */
object NoCalls : Calls {
    override suspend fun <T> get(path: String, kind: KSerializer<T>, limitMillis: Long) = Loaded<T>(problem = Problem.NotConnected)
    override suspend fun send(action: Action, limitMillis: Long) = Sent.NotSent(Problem.NotConnected)
    override suspend fun look(id: String, limitMillis: Long) = Sent.NotSent(Problem.NotConnected)
    override suspend fun perform(action: Action, patienceMillis: Long) = Sent.NotSent(Problem.NotConnected)
}
