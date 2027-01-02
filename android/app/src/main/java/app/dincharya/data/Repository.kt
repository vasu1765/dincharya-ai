package app.dincharya.data

import java.time.LocalDate
import java.time.OffsetDateTime
import java.time.YearMonth
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.StateFlow

/**
 * What a screen knows about one answer at this moment. DESIGN section 3 in these words:
 *
 * - loading, nothing saved: [data] is null, [loading]
 * - loading with saved data: [data], [saved], [loading]
 * - offline, as of: [data], [saved], [problem]
 * - offline, nothing saved for this view: [data] is null, [problem]
 *
 * [saved] is false only for an answer that the laptop gave at the last attempt. [asOf] belongs to [data].
 */
data class Loaded<out T>(
    val data: T? = null,
    val asOf: OffsetDateTime? = null,
    val saved: Boolean = false,
    val loading: Boolean = false,
    val problem: Problem? = null,
)

enum class Problem {
    /** No token on this phone. */
    NotConnected,

    /** No answer from the laptop: off, no cable, service stopped, or too slow. */
    NotReachable,

    /** Only for a change: the laptop is there, its service is not. Whether the service got it is not known. */
    ServiceAway,

    /** The laptop does not accept this token. */
    TokenRefused,

    /** The service runs, its database does not. */
    DatabaseAway,

    /** The database runs, but Dincharya is not switched on in it, as after a restore. */
    NotReady,

    /** Only for a change: the service runs, the bot that would do it does not. Nothing was handed in; the same action may be sent again. */
    BotOff,

    /** Only Panchang, and questions about it. */
    CalendarAway,

    /** The id is unknown: changed or cancelled meanwhile. */
    NotFound,

    /** An address that the app may not use: only https, or http://127.0.0.1 in the debug app. */
    BadAddress,

    /** The laptop answered, but this could not be read. */
    Unexpected,
}

/**
 * Today for the screen. [appointments] is null when there is no saved list for [date]: never the list of another day.
 * After midnight without a connection the list comes from the saved days ahead and [panchang] from the saved month.
 */
data class Today(
    val date: LocalDate,
    val appointments: List<Appointment>?,
    val more: Boolean,
    val panchang: Sky?,
    val routines: TodayRoutines,
    val bills: TodayBills,
    val learning: TodayLearning,
    val reflection: TodayReflection,
)

/** One question and its answer. Only in memory: neither is written to the phone. */
data class Exchange(val id: Long, val at: OffsetDateTime, val question: String, val reply: Reply)

/** The most characters of a question. */
const val QUESTION_LIMIT = 1000

/**
 * Everything the screens read. Each flow gives the saved answer first and then the fresh one. It asks the laptop when a screen
 * begins to collect and the last answer is older than 60 seconds, on [refresh], and after midnight. Collect with
 * collectAsStateWithLifecycle, then coming back to the front is a new beginning.
 *
 * "Now", "over" and "tomorrow" are not in the data: see phase() and seenFrom() in core/Clock.kt, with Clock.minutes().
 */
interface Repository {
    fun today(): Flow<Loaded<Today>>
    fun health(): Flow<Loaded<Health>>

    /** Both days included, at most 42. A day or week also comes out of a longer saved range. */
    fun agenda(from: LocalDate, to: LocalDate = from): Flow<Loaded<Agenda>>

    /** Active ones in the order of /rules, then paused ones. */
    fun schedules(): Flow<Loaded<Schedules>>
    fun yesterday(): Flow<Loaded<Yesterday>>
    fun panchangDay(date: LocalDate): Flow<Loaded<PanchangDay>>
    fun panchangMonth(month: YearMonth): Flow<Loaded<PanchangMonth>>

    /** Without a year: from today on. */
    fun festivals(year: Int? = null): Flow<Loaded<Festivals>>
    fun learning(): Flow<Loaded<Learning>>
    fun learningGoal(id: String): Flow<Loaded<LearningGoal>>
    fun routines(): Flow<Loaded<Routines>>
    fun routine(id: String): Flow<Loaded<Routine>>

    /** Without a year: this year. Another year changes only `paid`. */
    fun bills(year: Int? = null): Flow<Loaded<Bills>>
    fun reflection(): Flow<Loaded<Reflection>>

    /** The settings of Dincharya on the laptop, with the language of the app. */
    fun settings(): Flow<Loaded<SavedSettings>>

    /** Pull down, and "Try again": every flow that is collected asks once more. */
    fun refresh()

    /**
     * Sends one question, once. With a [Loaded.problem] the question is not in [conversation] and stays in the field;
     * it is never sent again by itself.
     */
    suspend fun ask(question: String): Loaded<Reply>

    /** The last 50 answered questions since the app was started. */
    val conversation: StateFlow<List<Exchange>>
}

/** The address, and whether a token is on this phone. The token itself is never given out. */
data class ConnectionState(val address: String, val hasToken: Boolean)

const val USUAL_ADDRESS = "http://127.0.0.1:8787"

interface Connections {
    /** How the laptop is reached at this moment, for one line on the screen. It changes only while a screen is open or a call is made. */
    val link: StateFlow<Link>

    /** Null until it has been read from the phone. */
    val state: StateFlow<ConnectionState?>

    /** The time of the newest saved answer, for "Delete saved data" and "last successful read". */
    val lastSaved: StateFlow<OffsetDateTime?>

    /** Asks for the state of the laptop and saves nothing. An empty [token] means the one on this phone. */
    suspend fun test(address: String, token: String = ""): Loaded<Health>

    /** Saves address and token without asking the laptop. Another address or token deletes the saved data. */
    suspend fun connect(address: String, token: String = ""): Problem?

    /** Deletes the token, and with it the saved data, the reminders on this phone and what they still had to send. */
    suspend fun forgetToken()

    /** "Delete saved data on this phone": the saved answers, the conversation and the reminders, not the token. */
    suspend fun deleteSavedData()
}

enum class Appearance { Phone, Light, Dark }

/** What belongs to this phone only. A change counts at once, and the phone keeps it. */
interface PhoneChoices {
    val appearance: StateFlow<Appearance>
    val showAmounts: StateFlow<Boolean>

    /** That of the last answer of [Repository.settings], so that the app starts in it. Null before the first connection. */
    val language: StateFlow<Language?>
    fun setAppearance(value: Appearance)
    fun setShowAmounts(value: Boolean)
    fun setLanguage(value: Language)
}
