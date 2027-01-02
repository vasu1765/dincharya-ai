@file:UseSerializers(MomentText::class)

package app.dincharya.reminders

import app.dincharya.data.Codes
import app.dincharya.data.MomentText
import java.time.Duration
import java.time.OffsetDateTime
import java.util.UUID
import kotlinx.serialization.Serializable
import kotlinx.serialization.UseSerializers

@Serializable(with = ChannelCodes::class)
enum class Channel { Telegram, PhoneFirst, Both }
object ChannelCodes : Codes<Channel>("ReminderChannel", Channel.entries, Channel.Telegram)

@Serializable
data class Reminder(val id: String, val eventId: String, val title: String, val starts: OffsetDateTime, val due: OffsetDateTime, val study: Boolean = false)

/** GET /v1/reminders, docs/engineering/m12/NOTIFY.md section 3. */
@Serializable
data class Feed(
    val channel: Channel,
    val thisPhone: Boolean,
    val armed: Int = 0,
    val reminders: List<Reminder> = emptyList(),
    val settled: List<String> = emptyList(),
)

enum class What { Shown, Done, Later }

/** One action for the laptop. [id] stays the same however often it is sent. */
@Serializable
data class Receipt(val id: String, val what: What, val reminder: Reminder, val at: OffsetDateTime, val minutes: Int? = null, val repeat: String? = null)

/** Later was pressed: [reminder] rings again. [id] is the action of that press. */
@Serializable
data class Again(val id: String, val reminder: Reminder, val at: OffsetDateTime)

/** One alarm. [again] is set for a second ringing. */
data class Ring(val reminder: Reminder, val at: OffsetDateTime, val again: String? = null) {
    val key get() = again ?: reminder.id
}

/** All that the phone keeps about reminders. Every function gives the book after one event; none knows Android or the laptop. */
@Serializable
data class Book(
    val phone: String = UUID.randomUUID().toString(),
    val channel: Channel = Channel.Telegram,
    /** The laptop says that another phone was chosen. */
    val otherPhone: Boolean = false,
    val checkedAt: OffsetDateTime? = null,
    val reminders: List<Reminder> = emptyList(),
    val again: List<Again> = emptyList(),
    /** What rang already, with its due time, so that nothing rings twice. */
    val rung: Map<String, OffsetDateTime> = emptyMap(),
    val receipts: List<Receipt> = emptyList(),
    /** The keys for which Android has an alarm. */
    val alarms: Set<String> = emptySet(),
    /** What the laptop knows to ring here, and since when. */
    val confirmed: Set<String> = emptySet(),
    val confirmedAt: OffsetDateTime? = null,
    /** Cleared, and not fetched again since: nothing can ring here. The choice stays, so the next answer of the laptop brings all back. */
    val cleared: Boolean = false,
) {
    val rings get() = reminders.filter { it.id !in rung }.map { Ring(it, it.due) } + again.map { Ring(it.reminder, it.at, it.id) }

    fun due(now: OffsetDateTime) = rings.filter { it.at <= now }.sortedBy { it.at }

    /** Reminders that must not ring or stay on the screen. An unsent press on this phone is newer than what the laptop says. */
    fun settledBy(feed: Feed) = feed.settled.toSet() - receipts.filter { it.what != What.Shown }.map { it.reminder.id }.toSet()

    fun fetched(feed: Feed, now: OffsetDateTime): Book {
        if (!feed.thisPhone || feed.channel == Channel.Telegram) return copy(
            channel = Channel.Telegram, otherPhone = !feed.thisPhone && feed.channel != Channel.Telegram, checkedAt = now,
            reminders = emptyList(), again = emptyList(), confirmed = emptySet(), confirmedAt = null, cleared = false,
        )
        val settled = settledBy(feed)
        val coming = feed.reminders.map { it.id }.toSet()
        // The laptop lists only what it has not sent itself. One that is due about now and not settled still rings here.
        val sentThere = reminders.filter { it.id !in coming && it.due <= now + NEAR }
        return copy(
            channel = feed.channel, otherPhone = false, checkedAt = now,
            reminders = (sentThere + feed.reminders).filter { it.id !in settled && it.due > now - KEPT },
            again = again.filter { it.reminder.id !in settled },
            rung = rung.filterValues { it > now - KEPT },
            confirmed = if (feed.armed == 0) emptySet() else confirmed, cleared = false,
        )
    }

    /** What the laptop confirmed: [now] counts at once, also when the next look is lost. */
    fun chosen(now: Channel) = copy(
        channel = now, otherPhone = false, confirmed = emptySet(), confirmedAt = null, cleared = false,
        reminders = if (now == Channel.Telegram) emptyList() else reminders, again = if (now == Channel.Telegram) emptyList() else again,
    )

    /** No title stays. Receipts need none to be sent; with [receiptsToo] they are lost. */
    fun cleared(receiptsToo: Boolean) = copy(
        reminders = emptyList(), again = emptyList(), checkedAt = null, confirmed = emptySet(), confirmedAt = null, cleared = true,
        receipts = if (receiptsToo) emptyList() else receipts.map { it.copy(reminder = it.reminder.copy(title = "")) },
    )

    /** It is on the screen. Without [shown], as with notifications off, the laptop hears nothing and Telegram sends its backup. */
    fun rang(ring: Ring, now: OffsetDateTime, shown: Boolean = true) = copy(
        rung = if (ring.again == null) rung + (ring.reminder.id to ring.reminder.due) else rung,
        again = again.filter { it.id != ring.again },
        receipts = if (shown) receipts + Receipt(newId(), What.Shown, ring.reminder, now, repeat = ring.again) else receipts,
    )

    fun done(reminder: Reminder, now: OffsetDateTime) = copy(
        again = again.filter { it.reminder.eventId != reminder.eventId },
        receipts = receipts + Receipt(newId(), What.Done, reminder, now),
    )

    /** A newer Later replaces an older one of the same event. */
    fun later(reminder: Reminder, minutes: Int, now: OffsetDateTime): Book {
        val press = Receipt(newId(), What.Later, reminder, now, minutes)
        return copy(
            again = again.filter { it.reminder.eventId != reminder.eventId } + Again(press.id, reminder, now.plusMinutes(minutes.toLong())),
            receipts = receipts + press,
        )
    }

    /** The laptop has worked off this action. [stored] is false when Done came before, or the event is cancelled. */
    fun answered(receipt: Receipt, stored: Boolean) = copy(
        receipts = receipts.filter { it.id != receipt.id },
        again = if (stored) again else again.filter { it.id != receipt.id },
    )

    /** What to tell the laptop about the alarms, or null when it knows. */
    fun toConfirm(rings: Boolean, now: OffsetDateTime): Set<String>? {
        if (channel == Channel.Telegram || cleared) return null
        val here = if (rings) reminders.filter { it.id !in rung }.map { it.id }.toSet() else emptySet()
        val old = confirmedAt == null || confirmedAt < now - CONFIRM || confirmedAt > now
        return here.takeIf { old || !confirmed.containsAll(here) || here.isEmpty() && confirmed.isNotEmpty() && !rings }
    }

    fun confirmed(ids: Set<String>, now: OffsetDateTime) = copy(confirmed = ids, confirmedAt = now)
}

/** The laptop's `settled` reaches ten minutes ahead and 48 hours back. */
private val NEAR = Duration.ofMinutes(9)
private val KEPT = Duration.ofHours(47)
private val CONFIRM = Duration.ofHours(6)

internal fun newId() = UUID.randomUUID().toString()
