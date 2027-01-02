@file:UseSerializers(DateText::class, TimeText::class)

package app.dincharya.ui.change

import app.dincharya.data.DateText
import app.dincharya.data.Schedule
import app.dincharya.data.TimeText
import java.time.LocalDate
import java.time.LocalTime
import kotlinx.serialization.Serializable
import kotlinx.serialization.UseSerializers
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.add
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.int
import kotlinx.serialization.json.intOrNull
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import kotlinx.serialization.json.put
import kotlinx.serialization.json.putJsonArray

// What the owner has chosen in the form, and how it goes to the laptop (WRITES section 2). No date is calculated here.

const val TITLE_LIMIT = 80

/** Pasted text can hold tabs and spaces that do not break. The laptop takes only ordinary spaces. */
internal fun String.onlySpaces() = map { if (it.isWhitespace() && it != '\n') ' ' else it }.joinToString("")
internal fun String.oneLine() = onlySpaces().replace(Regex("[ \n]+"), " ").trim()

enum class RepeatKind { No, Daily, Weekly, Monthly, Yearly, Lunar }
enum class Ends { Never, On, After }

@Serializable
data class RepeatDraft(
    val kind: RepeatKind = RepeatKind.No,
    val interval: Int = 1,
    val weekdays: Set<Int> = emptySet(),
    val days: Set<Int> = emptySet(),
    val lastDay: Boolean = false,
    /** "The second Wednesday" instead of [days]; -1 is the last one. Null: not chosen. */
    val nth: Int? = null,
    val nthWeekday: Int = 1,
    /** `clamp` or `skip`, asked only where a month may be too short. */
    val shortMonths: String? = null,
    val ends: Ends = Ends.Never,
    val until: LocalDate? = null,
    val count: Int = 10,
    val tithi: Int? = null,
    /** `shukla`, `krishna` or `both` */
    val paksha: String? = null,
    /** Null: every lunar month. */
    val month: String? = null,
    /** `review`, `first`, `last`; null: as in Settings. */
    val twoDays: String? = null,
) {
    /** The day of a yearly one is that of [date]. */
    fun mayBeMissing(date: LocalDate?) = kind == RepeatKind.Monthly && nth == null && days.any { it >= 29 } ||
        kind == RepeatKind.Yearly && date?.monthValue == 2 && date.dayOfMonth == 29
}

@Serializable
data class Draft(
    val text: String = "",
    val date: LocalDate? = null,
    val time: LocalTime? = null,
    val repeat: RepeatDraft = RepeatDraft(),
    /** False: the usual length of Settings, which the laptop puts in. */
    val lengthChosen: Boolean = false,
    val minutes: Int? = null,
    /** Null: the usual reminders of Settings. */
    val reminders: List<Int>? = null,
) {
    /** Nothing is chosen below the line, so the laptop reads the whole sentence. */
    val isSentence get() = date == null && time == null && repeat == RepeatDraft() && !lengthChosen && reminders == null
}

/** What is still needed, each said at its line. */
enum class Needs { Text, ShortName, Date, Time, Weekday, MonthDay, ShortMonths, Tithi, Paksha, EndDate, EndAfterStart }

internal fun Draft.needs(): List<Needs> {
    if (isSentence) return if (text.isBlank()) listOf(Needs.Text) else emptyList()
    return listOfNotNull(
        Needs.Text.takeIf { text.isBlank() },
        Needs.ShortName.takeIf { text.trim().length > TITLE_LIMIT },
        Needs.Date.takeIf { date == null && (repeat.kind == RepeatKind.No || repeat.kind == RepeatKind.Yearly) },
        Needs.Time.takeIf { time == null },
    ) + repeat.needs(date)
}

internal fun RepeatDraft.needs(date: LocalDate?): List<Needs> = listOfNotNull(
    Needs.Weekday.takeIf { kind == RepeatKind.Weekly && weekdays.isEmpty() },
    Needs.MonthDay.takeIf { kind == RepeatKind.Monthly && nth == null && days.isEmpty() && !lastDay },
    Needs.ShortMonths.takeIf { mayBeMissing(date) && shortMonths == null },
    Needs.Paksha.takeIf { kind == RepeatKind.Lunar && paksha == null },
    Needs.Tithi.takeIf { kind == RepeatKind.Lunar && tithi == null },
    Needs.EndDate.takeIf { hasEnd && ends == Ends.On && until == null },
    Needs.EndAfterStart.takeIf { hasEnd && ends == Ends.On && until != null && date != null && until < date },
)

private val RepeatDraft.hasEnd get() = kind != RepeatKind.No && kind != RepeatKind.Lunar

internal fun RepeatDraft.json(date: LocalDate?): JsonObject = buildJsonObject {
    fun every() { if (interval > 1) put("interval", interval) }
    when (kind) {
        RepeatKind.No -> { put("kind", "once"); put("date", "$date") }
        RepeatKind.Daily -> { put("kind", "daily"); every() }
        RepeatKind.Weekly -> { put("kind", "weekly"); putJsonArray("weekdays") { weekdays.sorted().forEach { add(it) } }; every() }
        RepeatKind.Monthly -> {
            put("kind", "monthly")
            putJsonArray("days") { if (nth == null) days.sorted().forEach { add(it) } }
            if (nth == null) { if (lastDay) put("last_day", true) }
            else putJsonArray("ordinals") { add(buildJsonObject { put("nth", nth); put("weekday", nthWeekday) }) }
            every()
        }
        RepeatKind.Yearly -> { put("kind", "yearly"); every() }
        RepeatKind.Lunar -> {
            put("kind", if (month == null) "lunar_monthly" else "lunar_yearly")
            put("tithi", tithi); put("paksha", paksha)
            if (month != null) put("month", month)
            if (twoDays != null) put("two_days", twoDays)
        }
    }
    if (mayBeMissing(date)) put("short_months", shortMonths)
    if (hasEnd) {
        if (date != null) put("from", "$date")
        when (ends) {
            Ends.Never -> {}
            Ends.On -> put("until", "$until")
            Ends.After -> put("count", count)
        }
    }
}

private fun minutesList(list: List<Int>) = JsonArray(list.sortedDescending().map(::JsonPrimitive))

/** The fields of `schedule.create`. */
internal fun Draft.newSchedule(): JsonObject = buildJsonObject {
    put("title", text.trim())
    put("time", "$time")
    put("repeat", repeat.json(date))
    if (lengthChosen) put("duration_minutes", minutes)
    reminders?.let { put("reminders_before", minutesList(it)) }
}

/** The fields of `schedule.change`: only what differs from [old]. Null: nothing differs. */
internal fun Draft.changeOf(old: Draft, id: String, revision: Int): JsonObject? {
    val changed = buildJsonObject {
        if (text.trim() != old.text) put("title", text.trim())
        if (time != old.time) put("time", "$time")
        if (repeat != old.repeat || date != old.date) put("repeat", repeat.json(date))
        if (minutes != old.minutes) put("duration_minutes", minutes)
        if (reminders != old.reminders) put("reminders_before", minutesList(reminders.orEmpty()))
    }
    return if (changed.isEmpty()) null else JsonObject(mapOf("schedule_id" to JsonPrimitive(id), "revision" to JsonPrimitive(revision)) + changed)
}

/** The form of a schedule that exists. Null when it cannot be changed here: a lunar one, or one whose rule is not known. */
internal fun Schedule.draft(): Draft? {
    val rule = repeat ?: return null
    fun text(name: String) = rule[name]?.jsonPrimitive?.contentOrNull
    fun number(name: String) = rule[name]?.jsonPrimitive?.intOrNull
    fun numbers(name: String) = (rule[name] as? JsonArray).orEmpty().map { it.jsonPrimitive.int }.toSet()
    val kind = when (text("kind")) {
        "once" -> RepeatKind.No
        "daily" -> RepeatKind.Daily
        "weekly" -> RepeatKind.Weekly
        "monthly" -> RepeatKind.Monthly
        "yearly" -> RepeatKind.Yearly
        else -> return null
    }
    val ordinals = (rule["ordinals"] as? JsonArray).orEmpty()
    if (ordinals.size > 1 || ordinals.isNotEmpty() && (numbers("days").isNotEmpty() || rule["last_day"]?.jsonPrimitive?.booleanOrNull == true)) return null
    val until = text("until")?.let(LocalDate::parse)
    val count = number("count")
    return Draft(
        title, text(if (kind == RepeatKind.No) "date" else "from")?.let(LocalDate::parse) ?: firstDay, time,
        RepeatDraft(
            kind, number("interval") ?: 1, numbers("weekdays"), numbers("days"), rule["last_day"]?.jsonPrimitive?.booleanOrNull == true,
            ordinals.firstOrNull()?.jsonObject?.get("nth")?.jsonPrimitive?.int, ordinals.firstOrNull()?.jsonObject?.get("weekday")?.jsonPrimitive?.int ?: 1,
            text("short_months"), if (until != null) Ends.On else if (count != null) Ends.After else Ends.Never, until, count ?: 10,
        ),
        lengthChosen = true, durationMinutes, remindersBefore.orEmpty(),
    )
}
