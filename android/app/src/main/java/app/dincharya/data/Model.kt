@file:UseSerializers(MomentText::class, DateText::class, TimeText::class, MonthText::class)

package app.dincharya.data

import java.time.LocalDate
import java.time.LocalTime
import java.time.OffsetDateTime
import java.time.YearMonth
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.UseSerializers
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonElement

// The answers of API.md section 3, field by field. ModelTest compares them with every file of tests/fixtures/api-v1.
// `null` means "not known" or "not chosen"; an empty list means "none". Each enum has `Other` for a code of a later version.
// A field that a later version adds gets a default value here, so that answers saved before it stay readable.

/** The envelope around every answer of /v1. */
@Serializable
data class Answer<T>(val asOf: OffsetDateTime, val today: LocalDate, val data: T)

// -- service ----------------------------------------------------------------------------------------------------------

@Serializable
data class Health(
    val api: String,
    val release: String?,
    val database: DatabaseState,
    val bot: Bot?,
    val reminders: ReminderHealth?,
    val maintenanceAt: OffsetDateTime?,
    val restoreCheck: Check?,
    val backupCopy: Check?,
    val approvalEnds: OffsetDateTime?,
)

@Serializable(with = DatabaseStates::class)
enum class DatabaseState { Ok, Unavailable, NotReady, Other }
object DatabaseStates : Codes<DatabaseState>("DatabaseState", DatabaseState.entries, DatabaseState.Other)

@Serializable
data class Bot(val receiving: Boolean, val sending: Boolean, /** Null: not known, or a service before this. */ val telegram: TelegramLook? = null)

/** What Telegram last said to the bot. [code]: 401 for a token that does not count, 409 for a second reader. */
@Serializable
data class TelegramLook(val state: TelegramState, val code: Int?, val since: OffsetDateTime)

@Serializable(with = TelegramStates::class)
enum class TelegramState { Ok, Away, Refused, Other }
object TelegramStates : Codes<TelegramState>("TelegramState", TelegramState.entries, TelegramState.Other)

@Serializable
data class ReminderHealth(
    val dueNow: Int,
    @SerialName("unconfirmed_7d") val unconfirmed: Int,
    @SerialName("missed_7d") val missed: Int,
    @SerialName("replies_unconfirmed_7d") val repliesUnconfirmed: Int,
    @SerialName("daily_unconfirmed_7d") val dailyUnconfirmed: Int,
    val datesOnHold: Int,
    val events: List<Trouble>,
)

@Serializable
data class Trouble(val kind: ReminderState, val title: String, val starts: OffsetDateTime)

@Serializable
data class Check(val at: OffsetDateTime?, val passedAt: OffsetDateTime?) {
    val failed get() = at != passedAt
}

// -- calendar ---------------------------------------------------------------------------------------------------------

/** `cancelled`: this date was taken out. `done`: the Done button of Telegram, not proof that something was done. */
@Serializable
data class Appointment(
    val id: String,
    val scheduleId: String,
    val title: String,
    val lunar: Boolean,
    val starts: OffsetDateTime,
    val ends: OffsetDateTime?,
    val durationMinutes: Int?,
    val cancelled: Boolean,
    val done: Boolean,
    val reminders: List<Reminder>,
)

@Serializable
data class Reminder(val minutesBefore: Int, val due: OffsetDateTime, val state: ReminderState)

/** `Unsettled`: due, and not finished yet. */
@Serializable(with = ReminderStates::class)
enum class ReminderState { Planned, Sent, Unconfirmed, Failed, Missed, Cancelled, Unsettled, Other }
object ReminderStates : Codes<ReminderState>("ReminderState", ReminderState.entries, ReminderState.Other)

/** After `plannedUntil` say "not planned yet", not "free". `more`: the list was cut. */
@Serializable
data class Agenda(
    val from: LocalDate,
    val to: LocalDate,
    val appointments: List<Appointment>,
    val more: Boolean,
    val plannedUntil: LocalDate,
)

@Serializable
data class Schedules(val schedules: List<Schedule>, val more: Boolean)

/** Of a paused schedule only id, revision and title are known. `next` is null when no date is planned yet. */
@Serializable
data class Schedule(
    val id: String,
    val revision: Int,
    val title: String,
    val state: ScheduleState,
    val kind: ScheduleKind?,
    val repeatText: String?,
    val firstDay: LocalDate?,
    val time: LocalTime?,
    val durationMinutes: Int?,
    val remindersBefore: List<Int>?,
    val next: OffsetDateTime?,
    /** From M12 on: the rule in the form of WRITES.md section 2, for the form that changes it. */
    val repeat: JsonObject? = null,
    /** The dates ahead that differ from the rule and can go back. Null from a service before this. */
    val changed: List<ChangedDate>? = null,
)

/** [starts] is what `date.restore` takes: of a moved date where it is now. [backTo]: where it goes then. */
@Serializable
data class ChangedDate(val kind: ChangedKind, val starts: OffsetDateTime, val backTo: OffsetDateTime)

@Serializable(with = ChangedKinds::class)
enum class ChangedKind { Skipped, Moved, Other }
object ChangedKinds : Codes<ChangedKind>("ChangedKind", ChangedKind.entries, ChangedKind.Other)

@Serializable(with = ScheduleStates::class)
enum class ScheduleState { Active, Paused, Other }
object ScheduleStates : Codes<ScheduleState>("ScheduleState", ScheduleState.entries, ScheduleState.Other)

@Serializable(with = ScheduleKinds::class)
enum class ScheduleKind { Once, Daily, Weekly, Yearly, Gregorian, Lunar, Other }
object ScheduleKinds : Codes<ScheduleKind>("ScheduleKind", ScheduleKind.entries, ScheduleKind.Other)

@Serializable
data class Yesterday(val date: LocalDate, val appointments: List<PastAppointment>, val more: Boolean)

/** One state for each reminder, in the order they were due. */
@Serializable
data class PastAppointment(val title: String, val starts: OffsetDateTime, val reminders: List<ReminderState>)

// -- Panchang ---------------------------------------------------------------------------------------------------------

/** 1 to 30; 15 is Purnima and 30 Amavasya. */
@Serializable
data class Tithi(val ordinal: Int, val paksha: Paksha, val name: String)

@Serializable(with = Pakshas::class)
enum class Paksha { Shukla, Krishna, Other }
object Pakshas : Codes<Paksha>("Paksha", Paksha.entries, Paksha.Other)

/** A Tithi that begins at this moment. */
@Serializable
data class TithiChange(val at: OffsetDateTime, val ordinal: Int, val paksha: Paksha, val name: String)

/**
 * What Today needs of the day. A null sunrise, sunset or Tithi is uncertain and never guessed.
 * `changes` is null only when the saved month had to stand in for the day: then they are not known here.
 */
@Serializable
data class Sky(
    val sunrise: OffsetDateTime?,
    val sunset: OffsetDateTime?,
    val tithiAtSunrise: Tithi?,
    val changes: List<TithiChange>?,
)

/** `month` and `changes` are null only when the saved month had to stand in for the day; a name inside `month` is null when uncertain. */
@Serializable
data class PanchangDay(
    val date: LocalDate,
    val place: String,
    val sunrise: OffsetDateTime?,
    val sunset: OffsetDateTime?,
    val tithiAtSunrise: Tithi?,
    val month: LunarMonths?,
    val changes: List<TithiChange>?,
    val festivals: List<Festival>,
)

@Serializable
data class LunarMonths(val purnimanta: LunarMonth?, val amanta: LunarMonth?)

@Serializable
data class LunarMonth(val name: String, val adhika: Boolean)

@Serializable
data class PanchangMonth(val month: YearMonth, val place: String, val days: List<SunDay>, val festivals: List<Festival>)

@Serializable
data class SunDay(val date: LocalDate, val sunrise: OffsetDateTime?, val sunset: OffsetDateTime?, val tithiAtSunrise: Tithi?)

@Serializable
data class Festival(val date: LocalDate, val name: String, val tradition: String, val source: String)

/** `missing`: festivals without a checked date in a year that the list covers. */
@Serializable
data class Festivals(val place: String, val festivals: List<Festival>, val missing: List<NoDates>)

@Serializable
data class NoDates(val year: Int, val names: List<String>)

// -- learning ---------------------------------------------------------------------------------------------------------

@Serializable
data class Learning(val enabled: Boolean, val goals: List<Goal>)

@Serializable
data class Goal(
    val id: String,
    val title: String,
    val state: GoalState,
    val targetDate: LocalDate?,
    val weeklyMinutes: Int?,
    val minutes: Int,
    val topicsDone: Int,
    val topics: Int,
    val nextTopic: String?,
    val nextSession: OffsetDateTime?,
    val planState: PlanState?,
    val revisionDue: Int,
)

@Serializable(with = GoalStates::class)
enum class GoalState { Active, Completed, Other }
object GoalStates : Codes<GoalState>("GoalState", GoalState.entries, GoalState.Other)

@Serializable(with = PlanStates::class)
enum class PlanState { Active, Paused, Other }
object PlanStates : Codes<PlanState>("PlanState", PlanState.entries, PlanState.Other)

@Serializable
data class LearningGoal(
    val enabled: Boolean,
    val goal: Goal?,
    val items: List<Topic>,
    val resources: List<Resource>,
    val reports: List<StudyReport>,
)

@Serializable
data class Topic(
    val id: String,
    val position: Int,
    val title: String,
    val state: TopicState,
    val score: Int?,
    val outOf: Int?,
    val reviseOn: LocalDate?,
)

@Serializable(with = TopicStates::class)
enum class TopicState { Pending, InProgress, Done, Skipped, Other }
object TopicStates : Codes<TopicState>("TopicState", TopicState.entries, TopicState.Other)

@Serializable
data class Resource(val topicId: String?, val kind: String, val title: String, val locator: String?)

@Serializable
data class StudyReport(
    val day: LocalDate,
    val topic: String,
    val result: StudyResult,
    val minutes: Int?,
    val score: Int?,
    val outOf: Int?,
)

@Serializable(with = StudyResults::class)
enum class StudyResult { Done, Partial, Skipped, QuizResult, Other }
object StudyResults : Codes<StudyResult>("StudyResult", StudyResult.entries, StudyResult.Other)

// -- routines ---------------------------------------------------------------------------------------------------------

/** This week, then last week. */
@Serializable
data class Routines(val enabled: Boolean, val weeks: List<RoutineWeek>)

/** One routine: the same weeks with only this one in them, and the owner's own steps. */
@Serializable
data class Routine(val enabled: Boolean, val weeks: List<RoutineWeek>, val steps: List<String>)

@Serializable
data class RoutineWeek(val weekStart: LocalDate, val items: List<RoutineCount>)

/** `notMarked`: planned days before today without a mark. It never means "not done". */
@Serializable
data class RoutineCount(
    val id: String,
    val name: String,
    val goalDays: Int,
    val markedDays: Int,
    val minutes: Int,
    val notMarked: List<LocalDate>,
    val days: List<RoutineDay>,
)

@Serializable
data class RoutineDay(val date: LocalDate, val planned: Boolean, val marked: Boolean)

// -- bills ------------------------------------------------------------------------------------------------------------

/** `open`: due today or before, and unpaid. `coming`: the next date of each bill within 31 days. `paid` is null when the part is off. */
@Serializable
data class Bills(val enabled: Boolean, val open: List<BillDue>, val coming: List<BillDue>, val paid: PaidBills?)

@Serializable
data class BillDue(val billId: String, val name: String, val occurrenceId: String, val due: OffsetDateTime)

@Serializable
data class PaidBills(val year: Int, val items: List<PaidBill>, val totalPaise: Long)

@Serializable
data class PaidBill(val billId: String, val name: String, val payments: Int, val amountPaise: Long)

// -- reflection -------------------------------------------------------------------------------------------------------

/** `time` is null when the part is off; the questions stay. */
@Serializable
data class Reflection(
    val time: LocalTime?,
    val questions: List<String>,
    @SerialName("written_7d") val written: Int,
    @SerialName("skipped_7d") val skipped: Int,
)

// -- settings of Dincharya, read only ---------------------------------------------------------------------------------

@Serializable
data class SavedSettings(
    val language: Language,
    val place: String,
    val timezone: String,
    val lunarConvention: LunarConvention?,
    val intercalation: Intercalation?,
    val remindersBefore: List<Int>?,
    val usualMinutes: Int?,
    val morningMessage: LocalTime?,
    val parts: Parts,
    val studyWindows: List<StudyWindow>,
    /** From M12 on; without it the settings can only be read. */
    val revision: Int? = null,
    val twoDays: String? = null,
    val birthBasis: String? = null,
)

@Serializable(with = Languages::class)
enum class Language { En, Hi, Hinglish, Other }
object Languages : Codes<Language>("Language", Language.entries, Language.Other)

@Serializable(with = LunarConventions::class)
enum class LunarConvention { Purnimanta, Amanta, Other }
object LunarConventions : Codes<LunarConvention>("LunarConvention", LunarConvention.entries, LunarConvention.Other)

@Serializable(with = Intercalations::class)
enum class Intercalation { Ordinary, Adhika, Both, Other }
object Intercalations : Codes<Intercalation>("Intercalation", Intercalation.entries, Intercalation.Other)

@Serializable
data class Parts(val learning: Boolean, val routines: Boolean, val bills: Boolean, val reflection: Boolean)

/** Weekdays: 1 is Monday. */
@Serializable
data class StudyWindow(val weekdays: List<Int>, val from: LocalTime, val to: LocalTime)

// -- dashboard --------------------------------------------------------------------------------------------------------

/** The answer as it comes. Screens get [Today], which also knows another day. */
@Serializable
data class Dashboard(
    val appointments: List<Appointment>,
    val more: Boolean,
    val panchang: Sky?,
    val routines: TodayRoutines,
    val bills: TodayBills,
    val learning: TodayLearning,
    val reflection: TodayReflection,
)

/** This week; on Monday last week. `weekStart` says which. */
@Serializable
data class TodayRoutines(val enabled: Boolean, val weekStart: LocalDate, val items: List<RoutineCount>)

@Serializable
data class TodayBills(val enabled: Boolean, val open: List<BillDue>, val coming: List<BillDue>)

@Serializable
data class TodayLearning(val enabled: Boolean, val next: List<NextTopic>, val revisionDue: Int)

@Serializable
data class NextTopic(val goalId: String, val goal: String, val topicId: String, val topic: String)

@Serializable
data class TodayReflection(
    val time: LocalTime?,
    val questions: Int,
    @SerialName("written_7d") val written: Int,
    @SerialName("skipped_7d") val skipped: Int,
)

// -- the Assistant ----------------------------------------------------------------------------------------------------

/** `text` of a `Change` is the sentence to send in Telegram. `link` is a route of the app. `proposal` is always null in M11. */
@Serializable
data class Reply(
    val kind: ReplyKind,
    val text: String,
    val link: String?,
    val language: Language,
    val options: List<Choice>,
    val proposal: JsonElement?,
)

@Serializable(with = ReplyKinds::class)
enum class ReplyKind { Answer, Change, Question, Unknown, Other }
object ReplyKinds : Codes<ReplyKind>("ReplyKind", ReplyKind.entries, ReplyKind.Other)

/** A press sends `text` as a new question. */
@Serializable
data class Choice(val label: String, val text: String)

// -- errors -----------------------------------------------------------------------------------------------------------

@Serializable
data class ErrorAnswer(val error: ErrorText)

@Serializable
data class ErrorText(val code: String, val message: String)
