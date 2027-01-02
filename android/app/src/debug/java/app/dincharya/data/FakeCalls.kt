package app.dincharya.data

import kotlinx.serialization.KSerializer
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive

/** The laptop for changes, with the invented answers of WRITES.md. [next] gives the answers of the next calls instead of the usual ones. */
class FakeCalls : Calls {
    val sent = mutableListOf<Action>()
    val looked = mutableListOf<String>()
    val next = ArrayDeque<Sent>()

    private var shown: JsonObject? = null
    private var shownBy: String? = null
    private val answers = mutableMapOf<String, ActionAnswer>()

    /** How a preview ended, by the id of the action that made it, as if it had happened in Telegram. */
    val closed = mutableMapOf<String?, String>()

    /** How often something was really changed: once for each id, as the laptop does it. */
    val saved = mutableSetOf<String>()

    override suspend fun <T> get(path: String, kind: KSerializer<T>, limitMillis: Long) = Loaded<T>(problem = Problem.NotConnected)
    override suspend fun perform(action: Action, patienceMillis: Long) = send(action)

    override suspend fun send(action: Action, limitMillis: Long): Sent {
        sent += action
        val answer = next.removeFirstOrNull() ?: usual(action)
        (answer as? Sent.Answered)?.answer?.let { one -> answers[action.id] = one; (one.result ?: one.refusal?.preview)?.takeIf { it["type"]?.jsonPrimitive?.content == "preview" }?.let { shown = it; shownBy = action.id } }
        if (answer is Sent.Answered) when (action.kind) { "preview.confirm" -> closed[shownBy] = "saved"; "preview.decline" -> closed[shownBy] = "declined" }
        if (answer is Sent.Answered && answer.answer.result?.get("type")?.jsonPrimitive?.content == "saved") saved += action.id
        return answer
    }

    override suspend fun look(id: String, limitMillis: Long): Sent {
        looked += id
        return next.removeFirstOrNull() ?: answers[id]?.let { Sent.Answered(it.copy(closed = closed[id])) } ?: Sent.NotSent(Problem.NotFound)
    }

    private fun usual(action: Action) = when (action.kind) {
        "preview.confirm" -> done(savedOf(shown))
        "preview.decline" -> done("""{"type":"declined"}""")
        "text.send" -> done(if ("yoga" in "${action.fields}".lowercase()) MOVE_YOGA else NEW_DENTIST)
        "settings.change" -> done(preview("settings", null, null))
        "schedule.create" -> done(NEW_DENTIST)
        "schedule.pause", "schedule.resume", "schedule.cancel" -> done(preview(action.kind.substringAfter('.'), "Walk", null, WALK))
        "date.skip" -> done(preview("skip", "Walk", null, """{"title":"Walk","starts":${action.fields["starts"]}}"""))
        "date.move" -> done(preview("move", "Walk", """{"title":"Walk","starts":${action.fields["to"]}}""", """{"title":"Walk","starts":${action.fields["starts"]}}"""))
        else -> done(preview(action.kind.substringAfter('.'), "Walk", null))
    }

    companion object {
        const val SAVED = """{"type":"saved","outcome":"created","schedule_id":"Dentist","revision":1,"text":"Dentist: Fri, 5 Mar 2027 at 4:00 PM","repeated":false}"""

        /** The sentence that the laptop answers to a confirmed preview. */
        private fun savedOf(shown: JsonObject?): String {
            val operation = shown?.get("operation")?.jsonPrimitive?.content
            val title = shown?.get("title")?.jsonPrimitive?.contentOrNull
            val (outcome, text) = when (operation) {
                "pause" -> "paused" to "Paused · $title"
                "resume" -> "resumed" to "Resumed · $title"
                "cancel" -> "cancelled" to "$title is cancelled."
                "skip" -> "skipped" to "Skipped once · $title"
                "move" -> "moved" to "$title is moved."
                "change" -> "changed" to "$title is changed."
                "settings" -> "settings" to "Settings saved."
                else -> return SAVED
            }
            return """{"type":"saved","outcome":"$outcome","schedule_id":"$title","revision":2,"text":"$text","repeated":false}"""
        }

        const val WALK = """{"title":"Walk","repeat_text":"Every Mon, Wed, Thu and Sat at 5:30 PM","repeat":{"kind":"weekly","weekdays":[1,3,4,6]},"time":"17:30","duration_minutes":40,"reminders_before":[0,15]}"""
        const val DENTIST = """{"title":"Dentist","repeat_text":"Fri, 5 Mar 2027","repeat":{"kind":"once","date":"2027-03-05"},"time":"16:00","duration_minutes":30,"reminders_before":[60],"first":"2027-03-05T16:00:00+05:30","dates":["2027-03-05T16:00:00+05:30"],"endless":false}"""
        val NEW_DENTIST = preview("create", "Dentist", DENTIST)
        val MOVE_YOGA = preview("move", "Yoga", """{"title":"Yoga","starts":"2027-03-05T08:00:00+05:30"}""", """{"title":"Yoga","starts":"2027-03-05T06:00:00+05:30"}""")

        fun preview(operation: String, title: String?, after: String?, before: String? = null, overlaps: String = "[]", confirm: Boolean = true, id: String = "preview-1") = """
            {"type":"preview","preview_id":"$id","revision":1,"digest":"d","expires":"2027-03-04T12:25:00+05:30","operation":"$operation","schedule_id":${title?.let { "\"$it\"" }},
             "title":${title?.let { "\"$it\"" }},"text":"The text of the bot: ${title ?: "Settings"}","before":$before,"after":$after,"notes":[],"overlaps":$overlaps,"can_confirm":$confirm,"confirm_label":"Confirm"}"""

        fun json(text: String): JsonObject = apiJson.parseToJsonElement(text).jsonObject
        fun done(result: String): Sent = Sent.Answered(ActionAnswer("", "", ActionState.Done, json(result)))
        fun refused(code: String, message: String = "", preview: String? = null): Sent =
            Sent.Answered(ActionAnswer("", "", ActionState.Refused, refusal = Refusal(code, message, preview?.let(::json))))
        val waiting: Sent = Sent.Answered(ActionAnswer("", "", ActionState.Waiting))
        val unknown: Sent = Sent.Unknown(Problem.NotReachable)
        val botOff: Sent = Sent.NotSent(Problem.BotOff, "bot_off", "The bot does not run now, so nothing was handed in")
        val offline: Sent = Sent.NotSent(Problem.NotReachable)
    }
}
