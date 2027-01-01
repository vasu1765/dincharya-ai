package app.dincharya.data

import java.time.LocalDate
import java.time.LocalTime
import java.time.OffsetDateTime
import java.time.YearMonth
import java.time.format.DateTimeFormatter
import kotlinx.serialization.ExperimentalSerializationApi
import kotlinx.serialization.KSerializer
import kotlinx.serialization.descriptors.PrimitiveKind
import kotlinx.serialization.descriptors.PrimitiveSerialDescriptor
import kotlinx.serialization.encoding.Decoder
import kotlinx.serialization.encoding.Encoder
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonNamingStrategy

/** New fields may appear in v1; the app ignores what it does not know. `weekStart` here is `week_start` in the answer. */
@OptIn(ExperimentalSerializationApi::class)
val apiJson = Json {
    ignoreUnknownKeys = true
    namingStrategy = JsonNamingStrategy.SnakeCase
}

/** A value that is a text in JSON. */
abstract class AsText<T>(name: String, private val read: (String) -> T, private val write: (T) -> String) : KSerializer<T> {
    override val descriptor = PrimitiveSerialDescriptor("app.dincharya.$name", PrimitiveKind.STRING)
    override fun deserialize(decoder: Decoder): T = read(decoder.decodeString())
    override fun serialize(encoder: Encoder, value: T) = encoder.encodeString(write(value))
}

object MomentText : AsText<OffsetDateTime>("Moment", OffsetDateTime::parse, DateTimeFormatter.ISO_OFFSET_DATE_TIME::format)
object DateText : AsText<LocalDate>("Date", LocalDate::parse, LocalDate::toString)
object TimeText : AsText<LocalTime>("Time", LocalTime::parse, LocalTime::toString)
object MonthText : AsText<YearMonth>("Month", YearMonth::parse, YearMonth::toString)

/**
 * The codes of an enum: `InProgress` is "in_progress". A code that this version of the app does not know becomes [other],
 * so one new word does not make the whole answer unreadable.
 */
abstract class Codes<E : Enum<E>>(name: String, all: List<E>, other: E) :
    AsText<E>(name, { code -> all.find { it.code == code } ?: other }, { it.code })

private val Enum<*>.code get() = name.replace(Regex("(?<=.)[A-Z]"), "_$0").lowercase()
