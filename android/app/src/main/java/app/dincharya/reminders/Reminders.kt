package app.dincharya.reminders

import android.content.Context
import android.content.Intent
import app.dincharya.core.appClock
import app.dincharya.core.now
import app.dincharya.data.Action
import app.dincharya.data.ActionState
import app.dincharya.data.AppData
import app.dincharya.data.Calls
import app.dincharya.data.Copies
import app.dincharya.data.Problem
import app.dincharya.data.Sent
import java.time.Clock
import java.time.Duration
import java.time.OffsetDateTime
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.launch
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withTimeoutOrNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonObjectBuilder
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonArray
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.jsonPrimitive
import kotlinx.serialization.json.put

/** What is in the way of reminders on this phone. Telegram then does the work, except after [BatteryLimited], which may only delay. */
enum class Missing { OtherPhone, NoPermission, ChannelOff, NoExactAlarms, BatteryLimited, NotConfirmed }

/** For the page "Reminders on this phone". */
data class RemindersState(
    val channel: Channel = Channel.Telegram,
    val next: Ring? = null,
    val armed: Int = 0,
    /** When the laptop last accepted the list of alarms; until then, and after a day without it, Telegram does not wait. */
    val confirmedAt: OffsetDateTime? = null,
    val checkedAt: OffsetDateTime? = null,
    /** Shown, Done and Later that the laptop does not have yet. */
    val unsent: List<Receipt> = emptyList(),
    val missing: List<Missing> = emptyList(),
    /** The phone was chosen, but its data was deleted or its token forgotten: nothing rings here until the laptop answers again. */
    val stopped: Boolean = false,
)

/** The phone itself: the one part of this package that only Android can answer. */
interface Device {
    fun load(): Book?
    fun save(book: Book)
    /** Only what keeps reminders from being shown or from ringing on time. */
    fun missing(): List<Missing>
    fun setAlarm(key: String, at: OffsetDateTime)
    fun cancelAlarm(key: String)
    /** [uncheckedSince]: the laptop did not answer, and what the phone knows is that old. */
    fun show(reminder: Reminder, uncheckedSince: OffsetDateTime?)
    fun hide(reminderId: String)
    fun hideAll()
    fun showOverdue(count: Int)
    /** [hourly]: look for changes. [soon]: something is still to be sent. */
    fun plan(hourly: Boolean, soon: Boolean)
}

class Reminders(private val device: Device, private val calls: Calls, private val clock: Clock = appClock) : Copies {
    private val lock = Mutex()                                  // the book; never held while the laptop is asked
    private val talk = Mutex()                                  // one conversation with the laptop at a time
    private val ringing = Mutex()                               // two alarms of one minute ring one after the other
    @Volatile
    private var book = device.load() ?: Book().also(device::save)
    private val shown = MutableStateFlow(stateOf(book))
    @Volatile
    private var clearings = 0                                   // what was asked before a clearing must not fill the book again

    val state: StateFlow<RemindersState> = shown

    /**
     * The owner chose a channel on this page. What the laptop said is given back for the page: only `done` has changed something.
     * Ask for the permission of Android after it, and then call [refresh].
     */
    suspend fun choose(channel: Channel): Sent {
        val sent = talk.withLock {
            calls.perform(action("reminder.channel") { put("channel", channel.code) }).also {
                if (it.ended == ActionState.Done) {
                    change { book -> book.chosen(channel) }
                    arm()
                }
            }
        }
        refresh(always = true)
        return sent
    }

    /**
     * Sends what waits, looks for changes, sets the alarms and confirms them. Call it when the app comes to the front and after each
     * change in the app. Does nothing while this phone is not chosen, unless [always]. True when the laptop knows everything.
     */
    suspend fun refresh(always: Boolean = false): Boolean {
        ringDue()
        if (book.channel != Channel.Telegram || book.receipts.isNotEmpty() || always) talk.withLock {
            send()
            if (book.channel != Channel.Telegram || always) {
                fetch(LIMIT)
                arm()
                confirm()
            }
        }
        ringDue()
        plan()
        return !open()
    }

    /** An alarm went off, or the phone was restarted: whatever is due rings, once. */
    suspend fun ringDue() {
        ringing.withLock {
            if (book.due(clock.now()).isEmpty()) return
            val checked = book.checkedAt
            if (checked == null || Duration.between(checked, clock.now()).abs() > FRESH) withTimeoutOrNull(AT_RING) { talk.withLock { fetch(AT_RING) } }
            change { old ->
                val now = clock.now()
                val visible = device.missing().none { it in HIDING }
                val (late, due) = old.due(now).partition { it.at < now - OVERDUE }
                val since = old.checkedAt?.takeIf { it < now - OVERDUE }
                if (visible) due.forEach { device.show(it.reminder, since) }
                if (visible && late.isNotEmpty()) device.showOverdue(late.size)
                due.fold(late.fold(old) { book, ring -> book.rang(ring, now, shown = false) }) { book, ring -> book.rang(ring, now, visible) }
            }
        }
    }

    /** [ringDue] and its receipts, for a receiver, which has only some seconds. */
    suspend fun ring() {
        ringDue()
        arm()                                                   // it may have brought new ones
        deliver()
    }

    suspend fun done(reminder: Reminder) = press(reminder) { done(reminder, clock.now()) }

    suspend fun later(reminder: Reminder, minutes: Int) = press(reminder) { later(reminder, minutes, clock.now()) }

    private suspend fun press(reminder: Reminder, step: Book.() -> Book) {
        // A notification action may already be in transit when the owner switches to Telegram or clears the phone.
        change { old -> if (old.cleared || old.channel == Channel.Telegram) old else old.step() }
        device.hide(reminder.id)
        arm()
        deliver()
    }

    /** After a restart, an update, or a change of the clock: from the phone's own list, before the laptop is asked. */
    suspend fun restore() {
        arm()
        ring()
    }

    /** The system settings changed or the page came to the front: [state] says what is missing now. */
    suspend fun look() = change { it }

    private suspend fun deliver() {
        plan()                                                  // first: the process may end while it sends
        withTimeoutOrNull(AT_PRESS) { talk.withLock { send() } }
        plan()
    }

    private suspend fun plan() = lock.withLock {
        device.plan(hourly = book.channel != Channel.Telegram, soon = open())
    }

    /** Something is still to be said, and trying again can help: without a token it cannot. */
    private fun open() = !book.cleared && (book.receipts.isNotEmpty() || toConfirm() != null)

    // -- the connection or the saved data goes ----------------------------------------------------------------------------

    /** Before the token goes: Telegram takes over at once, and what still waits is sent, if the laptop answers soon. */
    override suspend fun leaving() {
        withTimeoutOrNull(AT_LEAVING) {
            talk.withLock {
                if (book.channel != Channel.Telegram) calls.perform(armed(emptySet()), AT_LEAVING)
                send()
            }
        }
    }

    /** Alarms, notifications and titles go at once, also while something else talks with the laptop. */
    override suspend fun clear(receiptsToo: Boolean) {
        change { old ->
            clearings++
            (old.alarms + old.rings.map { it.key }).forEach(device::cancelAlarm)
            device.hideAll()
            old.cleared(receiptsToo).copy(alarms = emptySet())
        }
        plan()
    }

    override fun lookAgain() { background.launch { refresh() } }

    private suspend fun fetch(limit: Long) {
        val asked = clearings
        val answer = calls.get("reminders?phone=${book.phone}", Feed.serializer(), limit)
        if (answer.problem == Problem.NotConnected && !book.cleared) return clear(receiptsToo = false)      // the token is gone
        val feed = answer.takeIf { !it.saved && it.problem == null }?.data ?: return
        change { old ->
            if (clearings != asked) return@change old
            old.settledBy(feed).forEach(device::hide)
            old.fetched(feed, clock.now())
        }
    }

    /** Android replaces an alarm of the same key. All are set each time, because a force stop deletes them without a word. */
    private suspend fun arm() = change { old ->
        val rings = if (Missing.NoExactAlarms in device.missing()) emptyList() else old.rings
        (old.alarms - rings.map { it.key }.toSet()).forEach(device::cancelAlarm)
        rings.forEach { device.setAlarm(it.key, it.at) }
        old.copy(alarms = rings.map { it.key }.toSet())
    }

    private fun toConfirm() = book.toConfirm(device.missing().none { it in SILENT }, clock.now())

    private suspend fun confirm() {
        val ids = toConfirm() ?: return
        val asked = clearings
        if (calls.perform(armed(ids), CONFIRM_PATIENCE).ended == ActionState.Done) change { if (clearings == asked) it.confirmed(ids, clock.now()) else it }
    }

    private fun armed(ids: Set<String>) = action("reminder.armed") { put("reminders", buildJsonArray { ids.forEach { add(JsonPrimitive(it)) } }) }

    /** In their order. The first that stays open ends the round, so a Done never overtakes the Later before it. */
    private suspend fun send() {
        while (true) {
            val next = book.receipts.firstOrNull() ?: return
            val sent = calls.perform(Action(next.id, "reminder.${next.what.name.lowercase()}", next.fields()), RECEIPT_PATIENCE)
            if (sent.ended == null) return
            val outcome = (sent as Sent.Answered).answer.result?.get("outcome")?.jsonPrimitive?.contentOrNull
            change { it.answered(next, stored = outcome == null || outcome == "stored") }
        }
    }

    private fun Receipt.fields() = withPhone {
        put("reminder", reminder.id)
        put("at", at.toString())
        minutes?.let { put("minutes", it) }
        repeat?.let { put("repeat", it) }
    }

    private fun action(kind: String, more: JsonObjectBuilder.() -> Unit) = Action(newId(), kind, withPhone(more))

    private fun withPhone(more: JsonObjectBuilder.() -> Unit): JsonObject = buildJsonObject { put("phone", book.phone); more() }

    private suspend fun change(step: (Book) -> Book) = lock.withLock {
        val new = step(book)
        if (new != book) {
            if (book.channel != Channel.Telegram && new.channel == Channel.Telegram) device.hideAll()
            device.save(new)
            book = new
        }
        shown.value = stateOf(new)
    }

    private fun stateOf(book: Book): RemindersState {
        val chosen = book.channel != Channel.Telegram
        val old = book.confirmedAt == null || book.confirmedAt < clock.now() - DAY
        return RemindersState(
            book.channel, book.rings.filter { it.at > clock.now() }.minByOrNull { it.at }, book.alarms.size, book.confirmedAt, book.checkedAt, book.receipts,
            listOfNotNull(Missing.OtherPhone.takeIf { book.otherPhone }) + if (chosen) device.missing() + listOfNotNull(Missing.NotConfirmed.takeIf { old }) else emptyList(),
            stopped = chosen && book.cleared,
        )
    }

    companion object {
        @Volatile
        private var only: Reminders? = null

        /** The one of this process, for the page, the receivers and the job. */
        fun of(context: Context): Reminders = only ?: synchronized(this) {
            only ?: context.applicationContext.let { app -> Reminders(AndroidDevice(app), AppData.of(app).calls).also { only = it } }
        }

        /** For code without a coroutine, such as an activity that comes to the front. */
        fun refreshSoon(context: Context) { background.launch { of(context).refresh() } }

        /** The page of the system settings where the owner can change it, or null. */
        fun settingsFor(context: Context, missing: Missing): Intent? = systemSettings(context, missing)

        /** The permission to ask for with `RequestPermission`, or null if it is there or this Android has none. Call [refresh] afterwards. */
        fun permissionToAsk(context: Context): String? = AndroidDevice.permissionToAsk(context)

        internal val background = CoroutineScope(SupervisorJob() + Dispatchers.Default)
    }
}

internal val Channel.code get() = when (this) {
    Channel.Telegram -> "telegram"
    Channel.PhoneFirst -> "phone_first"
    Channel.Both -> "both"
}

/** Done or refused; null while the laptop has not said so. */
private val Sent.ended get() = (this as? Sent.Answered)?.answer?.state?.takeIf { it == ActionState.Done || it == ActionState.Refused }

private val HIDING = setOf(Missing.NoPermission, Missing.ChannelOff)
private val SILENT = HIDING + Missing.NoExactAlarms
private val OVERDUE = Duration.ofHours(1)
private val DAY = Duration.ofHours(24)
private val FRESH = Duration.ofSeconds(10)
private const val AT_RING = 2_500L
private const val AT_PRESS = 5_500L                             // with AT_RING below the ten seconds of a receiver
private const val AT_LEAVING = 4_000L
private const val LIMIT = 10_000L
private const val RECEIPT_PATIENCE = 5_000L
private const val CONFIRM_PATIENCE = 10_000L
