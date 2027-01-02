@file:UseSerializers(MomentText::class)

package app.dincharya.change

import app.dincharya.data.MomentText
import app.dincharya.data.Problem
import app.dincharya.data.apiJson
import java.time.OffsetDateTime
import kotlinx.serialization.Serializable
import kotlinx.serialization.UseSerializers
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.decodeFromJsonElement
import kotlinx.serialization.json.jsonPrimitive

// docs/engineering/m12/WRITES.md, sections 1 to 4, in Kotlin.

/** One tap. The same [id] again gives the stored answer and never a second change. */
@Serializable
data class Action(val id: String, val kind: String, val fields: JsonObject) {
    /** True when it can change something by itself. Everything else only makes or closes a preview. */
    val decides get() = kind == "preview.confirm" || kind == "choice" || kind == "text.send"
}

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
)

@Serializable
data class Option(val label: String, val choice: String)

@Serializable
data class Refusal(val code: String, val message: String, val preview: Preview? = null)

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
    data class Refused(val refusal: Refusal) : Look

    /** The bot has not finished it. That is not "failed". */
    data object Waiting : Look

    /** It certainly never reached the laptop, so nothing was changed. */
    data class NotHandedIn(val problem: Problem) : Look

    /** The connection broke: it may have been handed in. */
    data object Unsure : Look
}

/** Nothing is repeated here: [Change] decides that, with the same id. */
interface Actions {
    suspend fun send(action: Action): Look

    /** [Look.NotHandedIn] when the laptop does not know this id. */
    suspend fun look(id: String): Look
}

@Serializable
private class ActionData(val state: String, val result: JsonObject? = null, val refusal: Refusal? = null)

@Serializable
private class ActionAnswer(val data: ActionData)

/** The answer of the laptop to an action, as it came with 200 or 202. */
internal fun lookAt(text: String): Look = try {
    val data = apiJson.decodeFromString(ActionAnswer.serializer(), text).data
    when (data.state) {
        "done" -> Look.Done(resultOf(data.result!!))
        "refused" -> Look.Refused(data.refusal!!)
        else -> Look.Waiting
    }
} catch (_: RuntimeException) {
    Look.Refused(Refusal("internal", ""))                                // it is over, but this version cannot read how
}

private fun resultOf(result: JsonObject): Result = when (val type = result["type"]!!.jsonPrimitive.content) {
    "preview" -> Result.Check(apiJson.decodeFromJsonElement(result))
    "saved" -> apiJson.decodeFromJsonElement<Result.Saved>(result)
    "declined" -> Result.Declined
    "question", "answer" -> apiJson.decodeFromJsonElement<Result.Said>(result)
    else -> throw IllegalArgumentException(type)
}
