package app.dincharya.data

import app.dincharya.core.IST
import java.time.Clock
import java.time.Instant
import java.time.LocalDate
import java.time.YearMonth
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.flowOf
import kotlinx.serialization.KSerializer
import kotlinx.serialization.serializer

/** The moment of the example files: Tuesday, 9 February 2027, 7:05 AM in India. */
val exampleClock: Clock = Clock.fixed(Instant.parse("2027-02-09T01:35:00Z"), IST)

/** A file of tests/fixtures/api-v1. */
fun example(file: String): String =
    requireNotNull(FakeRepository::class.java.getResource("/api-v1/$file.json")) { "no example $file" }.readText()

/**
 * The example answers for tests and previews. `FakeRepository("dashboard.parts-off", "bills.off")` gives these files instead
 * of the usual ones. [problem] with [saved] is offline with saved data, without it nothing is known.
 *
 * Dates: the agenda is known from 1 February to 14 March 2027, the moons for February and March 2027; ids are not looked at.
 */
class FakeRepository(
    vararg files: String,
    private val saved: Boolean = false,
    private val problem: Problem? = null,
    private val loading: Boolean = false,
    private val clock: Clock = exampleClock,
) : Repository {
    private val chosen = files.associateBy { it.substringBefore('.') }

    /** How often a screen asked to refresh, and which questions it sent. */
    var refreshed = 0
        private set
    val asked = mutableListOf<String>()

    private val known get() = saved || problem == null && !loading

    private fun <T, R> give(file: String, kind: KSerializer<T>, make: (T) -> R?): Flow<Loaded<R>> {
        val answer = apiJson.decodeFromString(Answer.serializer(kind), example(file))
        val data = if (known) make(answer.data) else null
        val error = problem ?: Problem.NotReachable.takeIf { known && data == null }
        return flowOf(Loaded(data, answer.asOf.takeIf { data != null }, saved, loading, error))
    }

    private inline fun <reified T> give(name: String): Flow<Loaded<T>> = give(chosen[name] ?: name, serializer<T>()) { it }

    override fun today() = give(chosen["dashboard"] ?: "dashboard", Dashboard.serializer()) { it.today(LocalDate.now(clock)) }
    override fun health() = give<Health>("health")

    override fun agenda(from: LocalDate, to: LocalDate) = give(chosen["agenda"] ?: "agenda.month", Agenda.serializer()) {
        when {
            "agenda" in chosen -> it.copy(from = from, to = to)
            from < it.from || to > it.to -> null
            else -> it.part(from, to)
        }
    }

    override fun schedules() = give(chosen["schedules"] ?: "schedules.all", Schedules.serializer()) { it }
    override fun yesterday() = give<Yesterday>("yesterday")

    override fun panchangDay(date: LocalDate): Flow<Loaded<PanchangDay>> {
        val file = chosen["panchang-day"] ?: days[date.toString()]
        if (file != null) return give(file, PanchangDay.serializer()) { it }
        return give(month(YearMonth.from(date)), PanchangMonth.serializer()) { it.day(date) }
    }

    override fun panchangMonth(month: YearMonth) =
        give(chosen["panchang-month"] ?: month(month), PanchangMonth.serializer()) { it.takeIf { it.month == month } }

    override fun festivals(year: Int?) = when (year) {
        null -> give<Festivals>("festivals")
        2026 -> give("festivals.year", Festivals.serializer()) { it }
        2027 -> give("festivals", Festivals.serializer()) { all -> all.copy(festivals = all.festivals.filter { it.date.year == year }, missing = emptyList()) }
        else -> give("festivals.unknown-year", Festivals.serializer()) { all -> all.copy(missing = all.missing.map { it.copy(year = year) }) }
    }

    override fun learning() = give<Learning>("learning")
    override fun learningGoal(id: String) = give<LearningGoal>("learning-goal")
    override fun routines() = give<Routines>("routines")
    override fun routine(id: String) = give<Routine>("routine")
    override fun bills(year: Int?) = give(chosen["bills"] ?: if (year == 2026) "bills.last-year" else "bills", Bills.serializer()) { it }
    override fun reflection() = give<Reflection>("reflection")
    override fun settings() = give<SavedSettings>("settings")

    override fun refresh() { refreshed++ }

    private val talk = MutableStateFlow(emptyList<Exchange>())
    override val conversation: StateFlow<List<Exchange>> = talk

    /** The answers of the example questions; anything else gets `ask.unknown`, or the chosen file. */
    override suspend fun ask(question: String): Loaded<Reply> {
        asked += question
        if (problem != null) return Loaded(problem = problem)
        val answer = apiJson.decodeFromString(Answer.serializer(Reply.serializer()), example(chosen["ask"] ?: questions[question] ?: "ask.unknown"))
        talk.value += Exchange(asked.size.toLong(), answer.asOf, question, answer.data)
        return Loaded(answer.data, answer.asOf)
    }

    private fun month(month: YearMonth) = if (month.monthValue == 2) "panchang-month.uncertain" else "panchang-month"

    private val days = mapOf(
        "2027-02-09" to "panchang-day", "2027-03-06" to "panchang-day.festival",
        "2027-02-22" to "panchang-day.two-changes", "2027-02-20" to "panchang-day.uncertain",
    )
    private val questions = mapOf(
        "What is on today?" to "ask.answer", "आज की तिथि क्या है?" to "ask.answer-hindi",
        "When is Maha Shivaratri?" to "ask.answer-no-link", "Which bills are open?" to "ask.part-off",
        "Move yoga to 8 AM tomorrow" to "ask.change", "Parso ka panchang" to "ask.question",
    )
}

/** The choices of the phone, kept only in memory. */
class FakePhoneChoices(
    appearance: Appearance = Appearance.Phone, showAmounts: Boolean = true, language: Language? = null,
) : PhoneChoices {
    override val appearance = MutableStateFlow(appearance)
    override val showAmounts = MutableStateFlow(showAmounts)
    override val language = MutableStateFlow(language)
    override fun setAppearance(value: Appearance) { appearance.value = value }
    override fun setShowAmounts(value: Boolean) { showAmounts.value = value }
    override fun setLanguage(value: Language) { language.value = value }
}

/** A connection without a laptop. [problem] is the result of the test. */
class FakeConnections(hasToken: Boolean = true, private val problem: Problem? = null) : Connections {
    override val state = MutableStateFlow<ConnectionState?>(ConnectionState(USUAL_ADDRESS, hasToken))
    override val link = MutableStateFlow(Link(if (hasToken) LinkState.Connected else LinkState.NotSet))
    override val lastSaved = MutableStateFlow(if (hasToken) exampleHealth.asOf else null)

    private val exampleHealth get() = apiJson.decodeFromString(Answer.serializer(Health.serializer()), example("health"))

    override suspend fun test(address: String, token: String): Loaded<Health> =
        if (problem != null) Loaded(problem = problem) else exampleHealth.let { Loaded(it.data, it.asOf) }

    override suspend fun connect(address: String, token: String): Problem? {
        state.value = ConnectionState(address, token.isNotEmpty() || state.value?.hasToken == true)
        return null
    }

    override suspend fun forgetToken() { state.value = state.value?.copy(hasToken = false); lastSaved.value = null }
    override suspend fun deleteSavedData() { lastSaved.value = null }
}
