package app.dincharya.data

import kotlinx.serialization.ExperimentalSerializationApi
import kotlinx.serialization.KSerializer
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonNamingStrategy
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Test

/** The same examples as the Python tests. A field on one side alone, or a code that the app does not know, fails here. */
@OptIn(ExperimentalSerializationApi::class)
class ModelTest {
    private val strict = Json { namingStrategy = JsonNamingStrategy.SnakeCase; encodeDefaults = true }

    private val kinds: Map<String, KSerializer<*>> = mapOf(
        "health" to Health.serializer(), "dashboard" to Dashboard.serializer(), "agenda" to Agenda.serializer(),
        "schedules" to Schedules.serializer(), "panchang-day" to PanchangDay.serializer(), "panchang-month" to PanchangMonth.serializer(),
        "festivals" to Festivals.serializer(), "yesterday" to Yesterday.serializer(), "learning" to Learning.serializer(),
        "learning-goal" to LearningGoal.serializer(), "routines" to Routines.serializer(), "routine" to Routine.serializer(),
        "bills" to Bills.serializer(), "reflection" to Reflection.serializer(), "settings" to SavedSettings.serializer(),
        "ask" to Reply.serializer(),
    )

    private fun <T> again(kind: KSerializer<T>, text: String): JsonElement = strict.encodeToJsonElement(kind, strict.decodeFromString(kind, text))

    private fun again(file: String, text: String): JsonElement =
        if (file.startsWith("error.")) again(ErrorAnswer.serializer(), text)
        else again(Answer.serializer(kinds.getValue(file.substringBefore('.'))), text)

    private fun files() = strict.parseToJsonElement(example("index")).jsonArray
        .map { it.jsonObject.getValue("file").jsonPrimitive.content.removeSuffix(".json") }

    @Test
    fun `every example has exactly the fields and codes of the model`() {
        assertTrue(files().size > 50)
        for (file in files()) {
            val text = example(file)
            assertEquals(file, strict.parseToJsonElement(text).withoutNew(), again(file, text).withoutNew())
        }
    }

    /** The fields of M12 may be missing: an older laptop does not send them. Null and missing mean the same there. */
    private fun JsonElement.withoutNew(): JsonElement = when (this) {
        is JsonObject -> JsonObject(filterNot { (name, value) -> value is JsonNull && name in setOf("repeat", "revision", "two_days", "birth_basis", "changed", "telegram") }.mapValues { it.value.withoutNew() })
        is JsonArray -> JsonArray(map { it.withoutNew() })
        else -> this
    }

    @Test
    fun `every kind of answer has an example`() =
        assertEquals(kinds.keys + "error", files().map { it.substringBefore('.') }.toSet())

    @Test
    fun `this check sees a new field, a lost field and a new code`() {
        val text = example("yesterday")
        assertThrows(IllegalArgumentException::class.java) { again("yesterday", text.replaceFirst("\"more\"", "\"new\":1,\"more\"")) }
        assertThrows(IllegalArgumentException::class.java) { again("yesterday", text.replaceFirst("\"title\"", "\"name\"")) }
        val code = text.replaceFirst("\"sent\"", "\"read\"")
        assertNotEquals(strict.parseToJsonElement(code), again("yesterday", code))
    }

    @Test
    fun `the app reads an answer with new fields and new codes`() {
        val text = example("yesterday").replaceFirst("\"more\"", "\"new\":[1],\"more\"").replaceFirst("\"sent\"", "\"read\"")
        val data = apiJson.decodeFromString(Answer.serializer(Yesterday.serializer()), text).data
        assertEquals(listOf(ReminderState.Other), data.appointments.first().reminders)
    }
}
