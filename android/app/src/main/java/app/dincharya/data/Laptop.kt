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
import java.net.SocketTimeoutException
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
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.SharingStarted
import kotlinx.coroutines.flow.channelFlow
import kotlinx.coroutines.flow.combine
import kotlinx.coroutines.flow.distinctUntilChanged
import kotlinx.coroutines.flow.drop
import kotlinx.coroutines.flow.filter
import kotlinx.coroutines.flow.filterNotNull
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.flow.flatMapLatest
import kotlinx.coroutines.flow.flow
import kotlinx.coroutines.flow.flowOn
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.flow.merge
import kotlinx.coroutines.flow.shareIn
import kotlinx.coroutines.flow.stateIn
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import kotlinx.coroutines.withTimeoutOrNull
import kotlinx.serialization.KSerializer

private const val DASHBOARD = "dashboard"
private const val FRESH_SECONDS = 60L
private val PAUSES = listOf(1_000L, 2_000, 5_000, 10_000, 20_000, 40_000, 60_000)     // between two looks at a laptop that is away
private const val REFRESH = 120_000L       // an open screen asks again
private const val KEPT_DAYS = 60L          // since the last read of a path; what is asked again stays
private const val KEPT_QUESTIONS = 50

/** What the phone holds beside the saved answers, for its reminders: titles, alarms and notifications. */
interface Copies {
    /** The token is about to go, and still counts. Takes some seconds at most. */
    suspend fun leaving()
    suspend fun clear(receiptsToo: Boolean)

    /** There is a connection, perhaps a new one. Does not wait for the laptop. */
    fun lookAgain()
}

private object NoCopies : Copies {
    override suspend fun leaving() = Unit
    override suspend fun clear(receiptsToo: Boolean) = Unit
    override fun lookAgain() = Unit
}

/** The laptop behind the screens: its answers, the copies of them on this phone, and the way to it. */
@OptIn(ExperimentalCoroutinesApi::class)
class Laptop(
    private val store: AnswerStore,
    private val keys: ConnectionStore,
    private val scope: CoroutineScope,
    private val clock: Clock = appClock,
    private val io: CoroutineDispatcher = Dispatchers.IO,
    private val plainAllowed: (String) -> Boolean = { NetworkSecurityPolicy.getInstance().isCleartextTrafficPermitted(it) },
    private val network: PhoneNetwork = SteadyNetwork,
    private val copies: () -> Copies = { NoCopies },
    private val open: (Connection) -> Wire = { Api(it.address, it.token) },
) : Repository, Connections, Calls {
    /** From one change of the connection, or deletion, to the next. What an older one still brings is not saved any more. */
    private inner class Session(val address: String, val connection: Connection?) {
        val wire = connection?.let(open)
        val local get() = connection?.address?.host == "127.0.0.1"
    }

    private val session = MutableStateFlow<Session?>(null)
    private val round = MutableStateFlow(0)
    private val tick = MutableStateFlow(0)                         // every open screen asks again, without a sign
    private val reached = ConcurrentHashMap<String, Instant>()      // paths whose last attempt went well, and when

    override val link = MutableStateFlow(Link(LinkState.Trying))
    override val lastSaved = MutableStateFlow<OffsetDateTime?>(null)
    override val conversation = MutableStateFlow(emptyList<Exchange>())
    override val state = session.map { it?.run { ConnectionState(address, connection != null) } }
        .stateIn(scope, SharingStarted.Eagerly, null)

    init {
        scope.launch(io) {
            lastSaved.compareAndSet(null, disk { store.newest() }?.atZone(IST)?.toOffsetDateTime())
            val restored = restored(keys.address(), keys.token())
            synchronized(this@Laptop) { if (session.value == null) enter(restored) }
        }
    }

    private fun enter(next: Session) {
        link.value = Link(if (next.connection == null) LinkState.NotSet else LinkState.Trying, lastGood = lastSaved.value)
        session.value = next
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

    /** Also for a screen that is opened later: after a change no earlier answer is fresh, not even one that is still on its way. */
    override fun refresh() = synchronized(this) {
        round.update { it + 1 }
        reached.clear()
    }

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
            var fresh = isFresh(path)
            var problem: Problem? = null
            var asked = round.value
            var tried = if (fresh) clock.today() else null
            var ticked = tick.value
            combine(round, clock.minutes(), looking) { number, now, tick -> Triple(number, now.toLocalDate(), tick) }.collect { (number, day, tick) ->
                fun state(loading: Boolean): Loaded<R> {
                    val shown = answer?.let { seen(it, day) }
                    return Loaded(shown?.data, shown?.asOf, shown != null && !fresh, loading || shown == null && problem == null, problem)
                }
                val begins = number != asked || day != tried
                val again = tick != ticked && (problem != null || !isFresh(path))
                ticked = tick
                // without a sign: after a return of the laptop, now and then while it is there, and each minute while it is still in yesterday
                if (begins || again || problem == null && answer?.today != day) {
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

    private fun isFresh(path: String) = reached[path]?.let { Duration.between(it, clock.instant()).seconds in 0..FRESH_SECONDS } == true

    private suspend fun <T> load(session: Session, path: String, kind: KSerializer<T>): Pair<Answer<T>?, Problem?> {
        val wire = session.wire ?: return null to Problem.NotConnected
        reached.remove(path)
        val asked = round.value
        return try {
            val text = wire.get(path)
            note(session, LinkState.Connected)
            val answer = parse(text, kind) ?: return null to Problem.Unexpected
            keep(session, path, text, asked)
            if (path == DASHBOARD) scope.launch(io) { keepAhead(session) }
            answer to null
        } catch (error: IOException) {
            note(session, error)
            null to problemOf(error)
        }
    }

    // -- the way to the laptop -----------------------------------------------------------------------------------------

    private fun note(session: Session, error: IOException) = note(session, linkOf(error, network.online(), session.local))

    /** When it comes back, every open screen with a problem asks again at once, so no old mark stays. */
    private fun note(session: Session, found: LinkState) = synchronized(this) {
        if (this.session.value !== session) return@synchronized
        val before = link.value
        link.value = Link(found, lastGood = if (found == LinkState.Connected) clock.now() else before.lastGood)
        if (before.state.mayReturn && found == LinkState.Connected) tick.update { it + 1 }
    }

    /**
     * Lives while a screen is open: looks for a lost laptop with growing pauses, at once after a change of the network, and lets the
     * screens ask again now and then while all is well.
     */
    private val looking = channelFlow {
        launch { tick.collect { send(it) } }
        val changes = MutableStateFlow(0)
        launch { network.changes.drop(1).collect { changes.update { it + 1 } } }
        var seen = 0
        var failures = 0
        while (true) {
            val away = link.value.state.mayReturn
            val networkChanged = withTimeoutOrNull(if (away) PAUSES[minOf(failures, PAUSES.lastIndex)] else REFRESH) {
                merge(changes.filter { it != seen }.map { true }, link.filter { it.state.mayReturn != away }.map { false }).first()
            }
            when {
                networkChanged == true -> { seen = changes.value; failures = 0; probe() }
                networkChanged == false -> Unit
                away -> { failures++; probe() }
                else -> { failures = 0; tick.update { it + 1 } }
            }
        }
    }.shareIn(scope, SharingStarted.WhileSubscribed(), replay = 1)

    /** One small question, so that not every open part of a screen has to wait for a laptop that is away. */
    private suspend fun probe() {
        val session = session.value ?: return
        val wire = session.wire ?: return
        link.update { if (it.state.mayReturn) it.copy(trying = true) else it }
        try {
            when (parse(wire.get("health"), Health.serializer())?.data?.database) {
                DatabaseState.Unavailable -> note(session, LinkState.DatabaseAway)
                DatabaseState.NotReady -> note(session, LinkState.NotReady)
                else -> note(session, LinkState.Connected)
            }
        } catch (error: IOException) {
            note(session, error)
        }
    }

    // -- copies on this phone -------------------------------------------------------------------------------------------

    private fun keep(session: Session, path: String, text: String, asked: Int) {
        synchronized(this) {
            if (this.session.value !== session) return
            val now = clock.now()
            if (round.value == asked) reached[path] = now.toInstant()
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
            val text = wire.ask(question)
            note(session, LinkState.Connected)
            val answer = parse(text, Reply.serializer()) ?: return@withContext Loaded(problem = Problem.Unexpected)
            synchronized(this@Laptop) {
                if (this@Laptop.session.value === session) conversation.update {
                    (it + Exchange((it.lastOrNull()?.id ?: 0L) + 1, clock.now(), question, answer.data)).takeLast(KEPT_QUESTIONS)
                }
            }
            Loaded(answer.data, answer.asOf)
        } catch (error: IOException) {
            note(session, error)
            Loaded(problem = problemOf(error))
        }
    }

    // -- without a screen ----------------------------------------------------------------------------------------------

    override suspend fun <T> get(path: String, kind: KSerializer<T>, limitMillis: Long): Loaded<T> = call(limitMillis, { it.get(path) }) { text, error ->
        if (error != null) Loaded(problem = problemOf(error))
        else text?.let { parse(it, kind) }?.let { Loaded(it.data, it.asOf) } ?: Loaded(problem = Problem.Unexpected)
    } ?: Loaded(problem = Problem.NotConnected)

    override suspend fun send(action: Action, limitMillis: Long): Sent = sent(limitMillis) { it.act(action) }

    override suspend fun look(id: String, limitMillis: Long): Sent = when (val found = sent(limitMillis) { it.get("actions/${plain(id)}") }) {
        // only "not found" says that the laptop never got it; any other trouble of this question leaves the action as it was
        is Sent.NotSent -> if (found.problem == Problem.NotFound) found else Sent.Unknown(found.problem)
        else -> found
    }

    private suspend fun sent(limitMillis: Long, work: suspend (Wire) -> String): Sent = call(limitMillis, work) { text, error ->
        when {
            error is NeverLeft -> Sent.NotSent(problemOf(error))
            error is ApiError && error.code != null && error.code != "internal" -> Sent.NotSent(problemOf(error), error.code, error.said)
            error != null -> Sent.Unknown(if (error is ApiError && error.behind) Problem.ServiceAway else problemOf(error))
            else -> text?.let { parse(it, ActionAnswer.serializer()) }?.let { Sent.Answered(it.data) } ?: Sent.Unknown(Problem.Unexpected)
        }
    } ?: Sent.NotSent(Problem.NotConnected)

    override suspend fun perform(action: Action, patienceMillis: Long): Sent {
        var last = send(action)
        withTimeoutOrNull(patienceMillis) {
            while (last.open) {
                delay(1_000)
                look(action.id).let { if (it !is Sent.Unknown) last = it }
            }
        }
        return last
    }

    private val Sent.open get() = this is Sent.Unknown || this is Sent.Answered && answer.state != ActionState.Done && answer.state != ActionState.Refused

    /** Null without a connection. The time limit counts as a laptop that is away. */
    private suspend fun <R> call(limitMillis: Long, work: suspend (Wire) -> String, answer: (String?, IOException?) -> R): R? = withContext(io) {
        val session = session.filterNotNull().first()
        val wire = session.wire ?: return@withContext null
        try {
            val text = withTimeoutOrNull(limitMillis) { work(wire) } ?: throw SocketTimeoutException("limit")
            note(session, LinkState.Connected)
            answer(text, null)
        } catch (error: IOException) {
            note(session, error)
            answer(null, error)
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
        if (!same && old != null) copies().clear(receiptsToo = false)
        copies().lookAgain()
        null
    }

    override suspend fun forgetToken() = withContext(io) {
        val address = session.filterNotNull().first().address
        copies().leaving()
        begin(Session(address, null), clear = true) { keys.forgetToken() }
        copies().clear(receiptsToo = true)
    }

    override suspend fun deleteSavedData() = withContext(io) {
        val now = session.filterNotNull().first()
        begin(Session(now.address, now.connection), clear = true) {}
        copies().clear(receiptsToo = false)
        copies().lookAgain()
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
        enter(next)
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
    error !is ApiError || error.behind -> Problem.NotReachable
    error.status == 401 -> Problem.TokenRefused
    error.status == 404 -> Problem.NotFound
    error.code == "database_unavailable" -> Problem.DatabaseAway
    error.code == "not_ready" -> Problem.NotReady
    error.code == "bot_off" -> Problem.BotOff
    error.code == "calendar_unavailable" -> Problem.CalendarAway
    else -> Problem.Unexpected
}
