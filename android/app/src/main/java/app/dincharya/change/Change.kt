package app.dincharya.change

import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.lifecycle.SavedStateHandle
import app.dincharya.core.now
import app.dincharya.data.Action
import app.dincharya.data.MomentText
import app.dincharya.data.Problem
import app.dincharya.data.apiJson
import java.time.Clock
import java.time.OffsetDateTime
import java.util.UUID
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.withTimeoutOrNull
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put

/** Why there is no result, or another one than expected. */
enum class Trouble { Offline, ServiceAway, NotConnected, BotOff, NotRun, Expired, Changed, Closed, Gone, NeedsChoice, Internal, Refused }

enum class Work {
    Idle,

    /** An answer is on its way. Every further tap does nothing. */
    Busy,

    /** The connection broke after something that may have changed something. It asks by itself, and nobody can confirm again. */
    Unsure,
}

/** What the page shows. At most one of [preview], [said] and [saved]; [trouble] can stand beside a preview. */
data class ChangeState(
    val preview: Preview? = null,
    val said: Result.Said? = null,
    val saved: Result.Saved? = null,
    val savedAt: OffsetDateTime? = null,
    val work: Work = Work.Idle,
    /** With [Work.Unsure]: the laptop is there, its service is not. */
    val serviceAway: Boolean = false,
    val trouble: Trouble? = null,
    /** The sentence of the laptop for [Trouble.Refused]. */
    val message: String? = null,
)

/**
 * One change from the tap to its result: DESIGN sections 4 and 5. Each tap is one [Action] with one id. The id is used again only
 * for the same content after a broken connection, so nothing can be changed twice.
 *
 * [handle] keeps the preview, an action that is under way and the result when Android ends the app; [Changes.unfinished] keeps the action also
 * when the owner closes the app.
 */
class Change(
    private val changes: Changes,
    private val scope: CoroutineScope,
    private val clock: Clock,
    private val handle: SavedStateHandle = SavedStateHandle(),
    private val newId: () -> String = { UUID.randomUUID().toString() },
    /** The id of each action that may bring a preview. */
    private val onCheck: (String) -> Unit = {},
    private val onSaved: (Result.Saved) -> Unit = {},
) {
    var state by mutableStateOf(ChangeState())
        private set

    private var action: Action? = null                                  // the last one without a result
    private var replaces: String? = null                                 // the preview that the owner left for the form
    private val wake = Channel<Unit>(Channel.CONFLATED)

    @Serializable
    private class Kept(
        val preview: Preview? = null, val action: Action? = null, val saved: Result.Saved? = null,
        @Serializable(MomentText::class) val savedAt: OffsetDateTime? = null,
    )

    init {
        handle.get<String>(KEPT)?.let { apiJson.decodeFromString(Kept.serializer(), it) }?.let { kept ->
            state = ChangeState(kept.preview, saved = kept.saved, savedAt = kept.savedAt)
            kept.action?.takeIf { it.decides }?.let { work(it, known = true) }
        }
    }

    /** Hands in something new. While another answer is awaited it does nothing. [title]: how an unfinished one is
     * called later. [onNotTaken]: the laptop did not take it. */
    fun start(kind: String, fields: JsonObject, title: String = "", onNotTaken: () -> Unit = {}) {
        if (state.work != Work.Idle) return
        val all = replaces?.takeIf { kind in CREATING }?.let { JsonObject(fields + ("replaces" to JsonPrimitive(it))) } ?: fields
        val again = action?.takeIf { it.kind == kind && it.fields == all }
        work(again ?: Action(newId(), kind, all), title = title, onNotTaken = onNotTaken)
    }

    fun confirm() {
        val shown = state.preview ?: return
        if (!shown.canConfirm || state.saved != null) return
        start("preview.confirm", buildJsonObject { put("preview_id", shown.previewId); put("revision", shown.revision); put("digest", shown.digest) }, shown.title ?: "")
    }

    fun choose(option: Option) = start("choice", buildJsonObject { put("choice", option.choice) })

    /** "Don't save". Nothing depends on the answer: without it the preview ends after 15 minutes. */
    fun decline() {
        if (state.work != Work.Idle) return
        state.preview?.let { shown -> changes.inBackground { send(Action(newId(), "preview.decline", buildJsonObject { put("preview_id", shown.previewId) })) } }
        clear()
    }

    /** Back to the filled form; the next preview takes the place of this one. */
    fun backToForm() {
        if (state.work != Work.Idle) return
        replaces = state.preview?.previewId ?: replaces
        show(ChangeState())
    }

    fun clear() {
        action = null
        replaces = null
        show(ChangeState())
    }

    fun askNow() { wake.trySend(Unit) }

    private fun work(now: Action, known: Boolean = false, title: String = "", onNotTaken: () -> Unit = {}) {
        action = now
        if (!known && !now.kind.startsWith("preview.")) onCheck(now.id)
        show(state.copy(work = if (known) Work.Unsure else Work.Busy, serviceAway = false, trouble = null, message = null))
        scope.launch {
            if (now.decides && !known && !changes.unfinished.add(now, title)) {
                onNotTaken()
                return@launch show(state.copy(work = Work.Idle, trouble = Trouble.Internal))
            }
            var pause = 2_000L
            var look = if (known) changes.calls.seek(now.id) else changes.calls.handIn(now)
            while (true) {
                when (val seen = look) {
                    Look.Waiting -> delay(1_000)
                    is Look.Unsure -> {
                        val away = seen.problem == Problem.ServiceAway
                        if (!now.decides) return@launch show(state.copy(work = Work.Idle, trouble = if (away) Trouble.ServiceAway else Trouble.Offline))
                        show(state.copy(work = Work.Unsure, serviceAway = away))
                        withTimeoutOrNull(pause) { wake.receive() }
                        pause = (pause * 2).coerceAtMost(15_000)
                    }
                    is Look.NotHandedIn -> {
                        changes.unfinished.remove(now.id)                // the same id waits for the next tap
                        val trouble = if (seen.message != null) Trouble.Refused else when (seen.problem) {
                            Problem.NotReachable -> Trouble.Offline
                            Problem.NotFound -> Trouble.NotRun                  // the laptop is there again and does not know it: it never arrived
                            Problem.BotOff -> Trouble.BotOff
                            Problem.NotConnected, Problem.TokenRefused, Problem.BadAddress -> Trouble.NotConnected
                            else -> Trouble.Internal
                        }
                        onNotTaken()
                        return@launch show(state.copy(work = Work.Idle, trouble = trouble, message = seen.message))
                    }
                    is Look.Done -> return@launch finish(now) { done(seen.result) }
                    is Look.Refused -> return@launch finish(now) { refused(seen) }
                }
                look = changes.calls.seek(now.id)
            }
        }
    }

    private fun finish(now: Action, next: () -> ChangeState) {
        action = null
        changes.unfinished.remove(now.id)
        val before = state.preview
        val result = next()
        show(result)
        if (result.preview != null && result.preview != before) onCheck(now.id)   // also a refusal can bring one
        result.saved?.let { changes.saved(); onSaved(it) }
    }

    private fun done(result: Result): ChangeState = when (result) {
        is Result.Check -> { replaces = null; ChangeState(result.preview) }
        is Result.Saved -> ChangeState(saved = result, savedAt = clock.now())
        is Result.Said -> ChangeState(said = result)
        Result.Declined -> ChangeState()
    }

    private fun refused(refusal: Look.Refused): ChangeState {
        val trouble = when (refusal.code) {
            "not_executed" -> Trouble.NotRun
            "expired" -> Trouble.Expired
            "changed" -> Trouble.Changed
            "superseded", "declined" -> Trouble.Closed
            "not_found" -> Trouble.Gone
            "needs_choice" -> Trouble.NeedsChoice
            "internal", "mismatch" -> Trouble.Internal
            else -> Trouble.Refused
        }
        return ChangeState(refusal.preview ?: state.preview.takeIf { trouble == Trouble.NotRun }, trouble = trouble, message = refusal.message)
    }

    private fun show(next: ChangeState) {
        state = next
        handle[KEPT] = apiJson.encodeToString(Kept.serializer(), Kept(next.preview, action, next.saved, next.savedAt))
    }

    private companion object {
        const val KEPT = "change"
        val CREATING = setOf(
            "schedule.create", "schedule.change", "schedule.pause", "schedule.resume", "schedule.cancel", "date.skip", "date.move", "date.restore", "settings.change",
        )
    }
}
