package app.dincharya.change

import android.content.Intent
import java.time.OffsetDateTime
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow

/** Where reminders come. */
enum class Channel { Telegram, PhoneFirst, Both }

/** What keeps this phone from ringing in time. */
enum class Missing { OtherPhone, NoPermission, ChannelOff, NoExactAlarms, BatteryLimited, NotConfirmed }

/** A Done or Later that the laptop has not taken yet. */
data class Unsent(val done: Boolean, val title: String, val at: OffsetDateTime)

data class RemindersState(
    /** Null until the laptop has said it. */
    val channel: Channel? = null,
    val nextTitle: String? = null,
    val nextAt: OffsetDateTime? = null,
    val armed: Int = 0,
    val checkedAt: OffsetDateTime? = null,
    val unsent: List<Unsent> = emptyList(),
    val missing: Set<Missing> = emptySet(),
    /** The phone was chosen, but nothing rings here until the laptop answers again. */
    val stopped: Boolean = false,
)

/** The reminders of this phone as the pages need them. Package N has them; the app joins the two in one place. */
interface PhoneReminders {
    val state: StateFlow<RemindersState>

    /** False when the laptop did not take the choice. */
    suspend fun choose(channel: Channel): Boolean
    /** [always]: also while Telegram is chosen, for the page that shows the choice. */
    fun refresh(always: Boolean = false)

    /** The page of Android where the owner can repair this. */
    fun settingsFor(missing: Missing): Intent?
}

object NoPhoneReminders : PhoneReminders {
    override val state = MutableStateFlow(RemindersState())
    override suspend fun choose(channel: Channel) = false
    override fun refresh(always: Boolean) {}
    override fun settingsFor(missing: Missing): Intent? = null
}
