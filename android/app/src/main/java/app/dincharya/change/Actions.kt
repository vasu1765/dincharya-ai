@file:UseSerializers(MomentText::class)

package app.dincharya.change

import app.dincharya.data.Action
import app.dincharya.data.ActionAnswer
import app.dincharya.data.ActionState
import app.dincharya.data.Calls
import app.dincharya.data.MomentText
import app.dincharya.data.Problem
import app.dincharya.data.Sent
import app.dincharya.data.apiJson
import java.time.OffsetDateTime
import kotlinx.serialization.Serializable
import kotlinx.serialization.UseSerializers
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.decodeFromJsonElement
import kotlinx.serialization.json.jsonPrimitive

// docs/engineering/m12/WRITES.md, sections 1 to 4, in Kotlin.

/** True when it can change something by itself. Everything else only makes or closes a preview. */
internal val Action.decides get() = kind == "preview.confirm" || kind == "choice" || kind == "text.send"

@Serializable
data class Overlap(val title: String, val starts: OffsetDateTime, val ends: OffsetDateTime? = null, val newStarts: OffsetDateTime, val newEnds: OffsetDateTime? = null)

/** [before] and [after] are a schedule (see [Version]), or the changed values of the settings. */
@Serializable
data class Preview(
    val previewId: String,
    val revision: Int,
    val digest: String,
    val expires: OffsetDateTime,
    val operation: String,
    val scheduleId: String? = null,
    val title: String? = null,
    val text: String,
    val before: JsonObject? = null,
    val after: JsonObject? = null,
    val notes: List<String> = emptyList(),
    val overlaps: List<Overlap> = emptyList(),
    val canConfirm: Boolean = true,
)

/** A schedule as the preview describes it. */
@Serializable
data class Version(
    val title: String? = null,
    val repeatText: String? = null,
    val time: String? = null,
    val durationMinutes: Int? = null,
    val remindersBefore: List<Int>? = null,
    val first: OffsetDateTime? = null,
    val dates: List<OffsetDateTime> = emptyList(),
    val endless: Boolean = true,
    val repeat: JsonObject? = null,
    /** Of a single date: `skip`, `move` and `restore`. */
    val starts: OffsetDateTime? = null,
)

@Serializable
data class Option(val label: String, val choice: String)

/** What a finished action brought. */
sealed interface Result {
    data class Check(val preview: Preview) : Result

    @Serializable
    data class Saved(val outcome: String, val scheduleId: String? = null, val text: String, val repeated: Boolean = false) : Result

    /** A question when nothing is decided yet; an answer may have buttons such as Undo. */
    @Serializable
    data class Said(val type: String, val text: String, val link: String? = null, val options: List<Option> = emptyList()) : Result {
        val asks get() = type == "question"
    }
    data object Declined : Result
}

/** What is known after one look at the laptop. */
sealed interface Look {
    data class Done(val result: Result) : Look
    data class Refused(val code: String, val message: String, val preview: Preview?) : Look

    /** The bot has not finished it. That is not "failed". */
    data object Waiting : Look

    /** It certainly never reached the laptop, or not as it was: nothing was changed. [message]: what the laptop says about the entries. */
    data class NotHandedIn(val problem: Problem, val message: String? = null) : Look

    /** The connection broke: it may have been handed in. */
    data class Unsure(val problem: Problem) : Look
}

/** Nothing is repeated here: [Change] decides that, with the same id. */
internal suspend fun Calls.handIn(action: Action): Look = when (val sent = send(action)) {
    is Sent.NotSent -> Look.NotHandedIn(sent.problem, sent.message.takeIf { sent.code == "invalid_parameter" })
    is Sent.Answered -> sent.answer.read()
    is Sent.Unknown -> Look.Unsure(sent.problem)
}

/** [Look.NotHandedIn] only when the laptop itself does not know this id. */
internal suspend fun Calls.seek(id: String): Look = when (val sent = look(id)) {
    is Sent.NotSent -> if (sent.problem == Problem.NotFound) Look.NotHandedIn(Problem.NotReachable) else Look.Unsure(sent.problem)
    is Sent.Answered -> sent.answer.read()
    is Sent.Unknown -> Look.Unsure(sent.problem)
}

/** How a preview ended. [Open]: it can still be confirmed. */
enum class Ended { Open, Saved, Declined, Expired, Changed, Superseded }

/** What became of the preview that the action [id] had made. Null: the laptop does not say it now. */
internal suspend fun Calls.ended(id: String): Ended? = (look(id) as? Sent.Answered)?.answer?.let { answer ->
    when (answer.closed) {
        null -> when {
            answer.state == ActionState.Waiting || answer.state == ActionState.Other -> null
            answer.result?.get("type")?.jsonPrimitive?.content == "saved" -> Ended.Saved
            else -> Ended.Open
        }
        "saved" -> Ended.Saved
        "declined" -> Ended.Declined
        "expired" -> Ended.Expired
        "changed" -> Ended.Changed
        "superseded" -> Ended.Superseded
        else -> null
    }
}

private fun ActionAnswer.read(): Look = try {
    when (state) {
        ActionState.Done -> Look.Done(resultOf(result!!))
        ActionState.Refused -> refusal!!.run { Look.Refused(code, message, preview?.let { apiJson.decodeFromJsonElement<Preview>(it) }) }
        else -> Look.Waiting
    }
} catch (_: RuntimeException) {
    Look.Refused("internal", "", null)                                   // it is over, but this version cannot read how
}

private fun resultOf(result: JsonObject): Result = when (val type = result["type"]!!.jsonPrimitive.content) {
    "preview" -> Result.Check(apiJson.decodeFromJsonElement(result))
    "saved" -> apiJson.decodeFromJsonElement<Result.Saved>(result)
    "declined" -> Result.Declined
    "question", "answer" -> apiJson.decodeFromJsonElement<Result.Said>(result)
    else -> throw IllegalArgumentException(type)
}
