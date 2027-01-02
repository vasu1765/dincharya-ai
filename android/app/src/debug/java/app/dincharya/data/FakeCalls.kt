package app.dincharya.data

import kotlinx.serialization.KSerializer
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive

/** The laptop for changes, with the invented answers of WRITES.md. [next] gives the answers of the next calls instead of the usual ones. */
class FakeCalls : Calls {
    val sent = mutableListOf<Action>()
    val looked = mutableListOf<String>()
    val next = ArrayDeque<Sent>()

    /** How often something was really changed: once for each id, as the laptop does it. */
    val saved = mutableSetOf<String>()

    override suspend fun <T> get(path: String, kind: KSerializer<T>, limitMillis: Long) = Loaded<T>(problem = Problem.NotConnected)
    override suspend fun perform(action: Action, patienceMillis: Long) = send(action)

    override suspend fun send(action: Action, limitMillis: Long): Sent {
        sent += action
        val answer = next.removeFirstOrNull() ?: usual(action)
        if (answer is Sent.Answered && answer.answer.result?.get("type")?.jsonPrimitive?.content == "saved") saved += action.id
        return answer
    }

    override suspend fun look(id: String, limitMillis: Long): Sent {
        looked += id
        return next.removeFirstOrNull() ?: Sent.NotSent(Problem.NotFound)
    }

    private fun usual(action: Action) = when (action.kind) {
        "preview.confirm" -> done(SAVED)
        "preview.decline" -> done("""{"type":"declined"}""")
        "text.send" -> done(preview("create", "Dentist", """{"title":"Dentist","repeat_text":"Fri, 5 Mar 2027","time":"16:00","duration_minutes":30,"reminders_before":[60],"first":"2027-03-05T16:00:00+05:30","dates":["2027-03-05T16:00:00+05:30"],"endless":false}"""))
        else -> done(preview(action.kind.substringAfter('.'), "Walk", null))
    }

    companion object {
        const val SAVED = """{"type":"saved","outcome":"created","schedule_id":"Dentist","revision":1,"text":"Dentist: Fri, 5 Mar 2027 at 4:00 PM","repeated":false}"""

        fun preview(operation: String, title: String, after: String?, before: String? = null, overlaps: String = "[]", confirm: Boolean = true, id: String = "preview-1") = """
            {"type":"preview","preview_id":"$id","revision":1,"digest":"d","expires":"2027-03-04T12:25:00+05:30","operation":"$operation","schedule_id":"$title",
             "title":"$title","text":"$title\nThu, 4 Mar 2027 at 5:30 PM","before":$before,"after":$after,"notes":[],"overlaps":$overlaps,"can_confirm":$confirm,"confirm_label":"Confirm"}"""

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
