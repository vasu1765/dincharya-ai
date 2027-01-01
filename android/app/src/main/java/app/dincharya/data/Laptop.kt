package app.dincharya.data

import android.database.sqlite.SQLiteException
import android.security.NetworkSecurityPolicy
import app.dincharya.core.IST
import app.dincharya.core.appClock
import app.dincharya.core.minutes
import app.dincharya.core.monday
import app.dincharya.core.now
import app.dincharya.core.today
import java.io.IOException
import java.net.URLEncoder
import java.time.Clock
import java.time.Duration
import java.time.Instant
import java.time.LocalDate
import java.time.OffsetDateTime
import java.time.YearMonth
import java.util.concurrent.ConcurrentHashMap
import kotlinx.coroutines.CoroutineDispatcher
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.SharingStarted
import kotlinx.coroutines.flow.combine
import kotlinx.coroutines.flow.distinctUntilChanged
import kotlinx.coroutines.flow.filterNotNull
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.flow.flatMapLatest
import kotlinx.coroutines.flow.flow
import kotlinx.coroutines.flow.flowOn
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.flow.stateIn
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import kotlinx.serialization.KSerializer

private const val DASHBOARD = "dashboard"
private const val FRESH_SECONDS = 60L
private const val KEPT_DAYS = 60L          // since the last read of a path; what is asked again stays
private const val KEPT_QUESTIONS = 50

/** The laptop behind the screens: its answers, the copies of them on this phone, and the way to it. */
@OptIn(ExperimentalCoroutinesApi::class)
class Laptop(
    private val store: AnswerStore,
    private val keys: ConnectionStore,
    private val scope: CoroutineScope,
    private val clock: Clock = appClock,
    private val io: CoroutineDispatcher = Dispatchers.IO,
    private val plainAllowed: (String) -> Boolean = { NetworkSecurityPolicy.getInstance().isCleartextTrafficPermitted(it) },
    private val open: (Connection) -> Wire = { Api(it.address, it.token) },
) : Repository, Connections {
    /** From one change of the connection, or deletion, to the next. What an older one still brings is not saved any more. */
    private inner class Session(val address: String, val connection: Connection?) {
        val wire = connection?.let(open)
    }

    private val session = MutableStateFlow<Session?>(null)
    private val round = MutableStateFlow(0)
    private val reached = ConcurrentHashMap<String, Instant>()      // paths whose last attempt went well, and when

    override val lastSaved = MutableStateFlow<OffsetDateTime?>(null)
    override val conversation = MutableStateFlow(emptyList<Exchange>())
    override val state = session.map { it?.run { ConnectionState(address, connection != null) } }
        .stateIn(scope, SharingStarted.Eagerly, null)

    init {
        scope.launch(io) {
            lastSaved.compareAndSet(null, disk { store.newest() }?.atZone(IST)?.toOffsetDateTime())
            session.compareAndSet(null, restored(keys.address(), keys.token()))
        }
    }

    private fun restored(address: String, token: String?): Session {
        val url = laptopAddress(address, plainAllowed)
        return Session(address, if (url != null && token != null) Connection(url, token) else null)
    }

    // -- reading --------------------------------------------------------------------------------------------------------

    override fun today() = read(DASHBOARD, Dashboard.serializer()) { answer, day ->
        if (answer.today == day) Answer(answer.asOf, day, answer.data.today(day)) else otherDay(answer, day)
    }

    override fun health() = read("health", Health.serializer())

    override fun agenda(from: LocalDate, to: LocalDate) =
        read(agendaPath(from, to), Agenda.serializer(), saved = { savedAgenda(from, to) }) { answer, _ -> answer }

    override fun schedules() = read("schedules?state=all", Schedules.serializer())

    override fun yesterday() = read("yesterday", Yesterday.serializer()) { answer, day -> answer.takeIf { it.data.date == day.minusDays(1) } }

    override fun panchangDay(date: LocalDate) =
        read(panchangPath(date), PanchangDay.serializer(), saved = { savedPanchang(date) }) { answer, _ -> answer }

    override fun panchangMonth(month: YearMonth) = read(monthPath(month), PanchangMonth.serializer())

    override fun festivals(year: Int?) = read("festivals" + (year?.let { "?year=$it" } ?: ""), Festivals.serializer()) { answer, day ->
        if (year != null) answer else answer.copy(data = answer.data.run { copy(festivals = festivals.filter { it.date >= day }) })
    }

    override fun learning() = read("learning", Learning.serializer())
    override fun learningGoal(id: String) = read("learning/goals/${plain(id)}", LearningGoal.serializer())
    override fun routines() = read("routines", Routines.serializer())
    override fun routine(id: String) = read("routines/${plain(id)}", Routine.serializer())

    override fun bills(year: Int?) = read("bills" + (year?.let { "?year=$it" } ?: ""), Bills.serializer()) { answer, day ->
        answer.copy(data = answer.data.on(day))
    }

    override fun reflection() = read("reflection", Reflection.serializer())
    override fun settings() = read("settings", SavedSettings.serializer())

    override fun refresh() = round.update { it + 1 }

    private fun agendaPath(from: LocalDate, to: LocalDate) = "agenda?from=$from&to=$to"
    private fun panchangPath(date: LocalDate) = "panchang/day?date=$date"
    private fun monthPath(month: YearMonth) = "panchang/month?month=$month"
    private fun plain(id: String) = URLEncoder.encode(id, "UTF-8")

    private fun <T> read(path: String, kind: KSerializer<T>): Flow<Loaded<T>> = read(path, kind) { answer, _ -> answer }

    /** [seen] is what an answer means on a day; null: nothing, because it was for another one. */
    private fun <T, R> read(
        path: String,
        kind: KSerializer<T>,
        saved: () -> Answer<T>? = { stored(path, kind) },
        seen: (Answer<T>, LocalDate) -> Answer<R>?,
    ): Flow<Loaded<R>> = session.filterNotNull().flatMapLatest { session ->
        flow {
            var answer = saved()
            var fresh = reached[path]?.let { Duration.between(it, clock.instant()).seconds in 0..FRESH_SECONDS } == true
            var problem: Problem? = null
            var asked = round.value
            var tried = if (fresh) clock.today() else null
            combine(round, clock.minutes()) { number, now -> number to now.toLocalDate() }.collect { (number, day) ->
                fun state(loading: Boolean): Loaded<R> {
                    val shown = answer?.let { seen(it, day) }
                    return Loaded(shown?.data, shown?.asOf, shown != null && !fresh, loading || shown == null && problem == null, problem)
                }
                val begins = number != asked || day != tried
                // a screen that stays open asks again each minute, without a sign, while the laptop is away or still in yesterday
                if (begins || problem == Problem.NotReachable || answer?.today != day) {
                    if (begins) emit(state(loading = true))
                    asked = number
                    tried = day
                    val (new, trouble) = load(session, path, kind)
                    if (new != null) answer = new
                    fresh = new != null
                    problem = trouble
                }
                emit(state(loading = false))
            }
        }
    }.distinctUntilChanged().flowOn(io)

    private suspend fun <T> load(session: Session, path: String, kind: KSerializer<T>): Pair<Answer<T>?, Problem?> {
        val wire = session.wire ?: return null to Problem.NotConnected
        reached.remove(path)
        return try {
            val text = wire.get(path)
            val answer = parse(text, kind) ?: return null to Problem.Unexpected
            keep(session, path, text)
            if (path == DASHBOARD) scope.launch(io) { keepAhead(session) }
            answer to null
        } catch (error: IOException) {
            null to problemOf(error)
        }
    }

    // -- copies on this phone -------------------------------------------------------------------------------------------

    private fun keep(session: Session, path: String, text: String) {
        synchronized(this) {
            if (this.session.value !== session) return
            val now = clock.now()
            reached[path] = now.toInstant()
            disk { store.save(path, text, now.toInstant()); lastSaved.value = now }
        }
    }

    private fun <T> stored(path: String, kind: KSerializer<T>): Answer<T>? = disk { store.load(path) }?.let { parse(it, kind) }

    /** Out of the newest saved range that has all these days. Part of a range would make the other days look free. */
    private fun savedAgenda(from: LocalDate, to: LocalDate): Answer<Agenda>? = disk { store.paths("agenda?") }?.firstNotNullOfOrNull { path ->
        val (first, last) = RANGE.matchEntire(path)?.destructured ?: return@firstNotNullOfOrNull null
        if (first <= "$from" && last >= "$to") stored(path, Agenda.serializer()) else null
    }?.run { copy(data = data.part(from, to)) }

    private fun savedPanchang(date: LocalDate): Answer<PanchangDay>? = stored(panchangPath(date), PanchangDay.serializer())
        ?: stored(monthPath(YearMonth.from(date)), PanchangMonth.serializer())?.let { month -> month.data.day(date)?.let { Answer(month.asOf, month.today, it) } }

    /** Today without a connection since midnight: the list of this day or none, the parts as they were. */
    private fun otherDay(answer: Answer<Dashboard>, day: LocalDate): Answer<Today> {
        val agenda = savedAgenda(day, day)
        val sky = savedPanchang(day)?.data?.run { Sky(sunrise, sunset, tithiAtSunrise, changes) }
        val parts = answer.data.today(day)
        return Answer(
            minOf(answer.asOf, agenda?.asOf ?: answer.asOf), day,
            parts.copy(appointments = agenda?.data?.appointments, more = agenda?.data?.more == true, panchang = sky),
        )
    }

    /** After each look at Today: this week and seven days ahead; once a day the moons of this month and the next. */
    private suspend fun keepAhead(session: Session) {
        val day = clock.today()
        disk { store.deleteBefore(clock.instant().minus(Duration.ofDays(KEPT_DAYS))) }
        load(session, agendaPath(day.monday(), day.plusDays(7)), Agenda.serializer())
        for (month in listOf(YearMonth.from(day), YearMonth.from(day).plusMonths(1))) {
            val path = monthPath(month)
            if (disk { store.savedAt(path) }?.atZone(IST)?.toLocalDate() != day) load(session, path, PanchangMonth.serializer())
        }
    }

    // -- asking ---------------------------------------------------------------------------------------------------------

    override suspend fun ask(question: String): Loaded<Reply> = withContext(io) {
        val session = session.filterNotNull().first()
        val wire = session.wire ?: return@withContext Loaded(problem = Problem.NotConnected)
        try {
            val answer = parse(wire.ask(question), Reply.serializer()) ?: return@withContext Loaded(problem = Problem.Unexpected)
            synchronized(this@Laptop) {
                if (this@Laptop.session.value === session) conversation.update {
                    (it + Exchange((it.lastOrNull()?.id ?: 0L) + 1, clock.now(), question, answer.data)).takeLast(KEPT_QUESTIONS)
                }
            }
            Loaded(answer.data, answer.asOf)
        } catch (error: IOException) {
            Loaded(problem = problemOf(error))
        }
    }

    // -- the connection -------------------------------------------------------------------------------------------------

    override suspend fun test(address: String, token: String): Loaded<Health> = withContext(io) {
        val (connection, wrong) = entered(address, token)
        if (connection == null) return@withContext Loaded(problem = wrong)
        try {
            parse(open(connection).get("health"), Health.serializer())?.let { Loaded(it.data, it.asOf) } ?: Loaded(problem = Problem.Unexpected)
        } catch (error: IOException) {
            Loaded(problem = problemOf(error))
        }
    }

    override suspend fun connect(address: String, token: String): Problem? = withContext(io) {
        val (new, wrong) = entered(address, token)
        if (new == null) return@withContext wrong
        val old = session.value?.connection
        val same = old != null && old.address == new.address && old.token == new.token
        val text = new.address.toString().removeSuffix("/")
        begin(Session(text, new), clear = !same) { keys.save(text, new.token) }
        null
    }

    override suspend fun forgetToken() = withContext(io) {
        val address = session.filterNotNull().first().address
        begin(Session(address, null), clear = true) { keys.forgetToken() }
    }

    override suspend fun deleteSavedData() = withContext(io) {
        val now = session.filterNotNull().first()
        begin(Session(now.address, now.connection), clear = true) {}
    }

    private suspend fun entered(address: String, token: String): Pair<Connection?, Problem?> {
        val url = laptopAddress(address, plainAllowed) ?: return null to Problem.BadAddress
        val text = token.trim().ifEmpty { session.filterNotNull().first().connection?.token } ?: return null to Problem.NotConnected
        return if (isToken(text)) Connection(url, text) to null else null to Problem.TokenRefused
    }

    private fun begin(next: Session, clear: Boolean, write: () -> Unit) = synchronized(this) {
        if (clear) {
            store.clear()
            reached.clear()
            lastSaved.value = null
            conversation.value = emptyList()
        }
        write()
        session.value = next
    }
}

private val RANGE = Regex("agenda\\?from=(.{10})&to=(.{10})")

/** Null when it cannot be read. Nothing of the answer goes into an error. */
private fun <T> parse(text: String, kind: KSerializer<T>): Answer<T>? = try {
    apiJson.decodeFromString(Answer.serializer(kind), text)
} catch (_: RuntimeException) {
    null
}

/** A full or broken storage must not hide a fresh answer. */
private fun <T> disk(work: () -> T): T? = try {
    work()
} catch (_: SQLiteException) {
    null
}

private fun problemOf(error: IOException): Problem = when {
    error !is ApiError -> Problem.NotReachable
    error.status == 401 -> Problem.TokenRefused
    error.status == 404 -> Problem.NotFound
    error.code == "database_unavailable" -> Problem.DatabaseAway
    error.code == "not_ready" -> Problem.NotReady
    error.code == "calendar_unavailable" -> Problem.CalendarAway
    else -> Problem.Unexpected
}
