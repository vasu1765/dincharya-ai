package app.dincharya.e2e

import androidx.compose.ui.semantics.SemanticsActions
import androidx.compose.ui.semantics.SemanticsProperties
import androidx.compose.ui.semantics.getOrNull
import androidx.compose.ui.test.SemanticsMatcher
import androidx.compose.ui.test.hasClickAction
import androidx.compose.ui.test.hasSetTextAction
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performTextInput
import androidx.compose.ui.test.performTextReplacement
import androidx.test.ext.junit.runners.AndroidJUnit4
import app.dincharya.R
import app.dincharya.core.IST
import app.dincharya.data.Appearance
import java.time.LocalDate
import java.time.format.DateTimeFormatter
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith

/**
 * Changes from the app, each proven on the screen and in the database or the simulated Telegram. tools/l2test/journeys.py does the
 * same without the screens. Every test has its own names, and its own times so that only the one about overlaps has some.
 */
@RunWith(AndroidJUnit4::class)
class ActionJourneyTest : Journey() {
    private val today = LocalDate.now(IST)

    /** Without digits: the bot would read a date or a time in them. */
    private fun named(name: String) = "$name " + (System.nanoTime() / 1000 % 10_000_000).toString().map { 'g' + (it - '0') }.joinToString("")
    private fun short(day: LocalDate) = day.format(DateTimeFormatter.ofPattern("MM-dd"))

    @Before
    fun start() {
        connected()
        data.choices.setAppearance(Appearance.Phone)
        data.choices.setShowAmounts(true)
    }

    @After
    fun everythingIsBack() {
        if (token.isNotEmpty()) listOf("found", "api on").forEach(::backend)
    }

    @Test
    fun oneLineWithAQuestion() {
        val name = named("Violin")
        tap(R.string.add)
        write("$name on ${today.plusDays(9)} at 8")
        tap(R.string.preview)
        choose("8 PM")
        see(word(R.string.not_saved_yet), name, "8:00 PM")
        assertFalse("saved before Confirm", "active" in backend("saved $name"))
        confirm()
        proves("saved $name", "active once 20:00", "android", "['${short(today.plusDays(9))} 20:00']")
        proves("say /rules $name", name, "8:00 PM")
        tap(R.string.open_schedule)
        see(name, "8:00 PM")
    }

    @Test
    fun weeklyByTheForm() {
        val name = named("Cello")
        tap(R.string.add)
        write(name)
        time(2, 10, "PM")
        tap(R.string.pick_repeat)
        tap(R.string.repeat_weekly)
        texts.getStringArray(R.array.weekdays).let { choose(it[1]); choose(it[3]) }
        tap(R.string.done_choosing)
        tap(R.string.pick_length)
        choose(word(R.string.minutes, 30))
        tap(R.string.done_choosing)
        tap(R.string.pick_reminders)
        tap(R.string.own_reminders)
        choose(word(R.string.time_before, word(R.string.minutes, 15)))
        tap(R.string.done_choosing)
        tap(R.string.preview)
        see(word(R.string.not_saved_yet), name, "2:10 PM to 2:40 PM")
        confirm()
        proves("saved $name", "active gregorian 14:10 30 [15] android")
        proves("say /rules $name", name, "2:10 PM")
    }

    @Test
    fun lunarByTheForm() {
        val name = named("Fast")
        tap(R.string.add)
        write(name)
        time(3, 20, "AM")
        tap(R.string.pick_repeat)
        tap(R.string.repeat_lunar)
        tap(R.string.shukla)
        press("11 · ")
        tap(R.string.done_choosing)
        tap(R.string.preview)
        see(word(R.string.t_needs_choice, word(R.string.settings_lunar)))          // nothing chosen yet on this laptop
        first(R.string.settings)
        press(word(R.string.settings_lunar))
        choose(word(R.string.settings_purnimanta))
        choose(word(R.string.inter_ordinary))
        tap(R.string.preview)
        confirm()
        place(R.string.today)                                            // the form stands there as it was
        tap(R.string.preview)
        see(word(R.string.not_saved_yet), name, word(R.string.first_dates), "3:20 AM")
        confirm()
        proves("saved $name", "active", "03:20", "android")
        proves("say /rules $name", name)
    }

    @Test
    fun changeTheTime() {
        val name = named("Banjo")
        made("$name every day at 1:20 PM for 10 minutes; none")
        open(name)
        tap(R.string.change_it)
        time(1, 40, "PM")
        tap(R.string.preview)
        see("1:40 PM to 1:50 PM", "1:20 PM to 1:30 PM")
        confirm()
        proves("saved $name", "cancelled daily 13:20", "active daily 13:40 10")
        proves("say /rules $name", "1:40 PM")
        tap(R.string.open_schedule)
        see("1:40 PM to 1:50 PM")
    }

    @Test
    fun twoAtOneTimeAreSavedAnyway() {
        val (first, second) = named("Harp") to named("Oboe")
        made("$first every day at 3:30 PM for 5 minutes; none")
        tap(R.string.add)
        write("$second on ${today.plusDays(9)} at 3:32 PM for 5 minutes; none")
        tap(R.string.preview)
        see(word(R.string.overlaps_title), first)
        tap(R.string.save_anyway)
        see(word(R.string.saved_plain))
        proves("saved $second", "active once 15:32")
        for (name in listOf(first, second)) backend("confirm Cancel $name")      // others look at these hours too
    }

    @Test
    fun pauseStartAgainAndCancel() {
        val name = named("Tabla")
        made("$name every day at 12:10 PM for 5 minutes; none")
        open(name)
        tap(R.string.pause_it)
        see(word(R.string.does_pause))
        confirm()
        proves("saved $name", "paused daily 12:10")
        tap(R.string.close)
        tap(R.string.resume_it)
        confirm()
        proves("saved $name", "active daily 12:10")
        tap(R.string.close)
        tap(R.string.cancel_it)
        see(word(R.string.does_cancel))
        tap(R.string.cancel_it)
        see(word(R.string.saved_plain))
        proves("saved $name", "cancelled daily 12:10")
        tap(R.string.close)
        gone(name)
    }

    @Test
    fun skipMoveAndBringBack() {
        val name = named("Gong")
        val day = today.plusDays(3)
        made("$name every day at 12:20 PM for 5 minutes; none")
        refresh()
        first(R.string.calendar)
        tap(R.string.view_day)
        repeat(3) { tap(R.string.day_after) }
        press("12:20 PM")
        tap(R.string.move_date)
        time(2, 50, "PM")
        tap(R.string.preview)
        confirm()
        assertFalse("${short(day)} 12:20" in proves("saved $name", "${short(day)} 14:50"))
        tap(R.string.close)
        back()
        press("2:50 PM")
        tap(R.string.bring_back)
        confirm()
        assertFalse("${short(day)} 14:50" in proves("saved $name", "${short(day)} 12:20"))
        tap(R.string.close)
        back()
        press("12:20 PM")
        tap(R.string.skip_date)
        see(word(R.string.does_skip))
        confirm()
        assertFalse(short(day) in proves("saved $name", "active"))
        open(name)                                                       // no day shows it any longer: only the page of the schedule brings it back
        press(word(R.string.bring_back_date, "").trim())
        confirm()
        proves("saved $name", "${short(day)} 12:20")
    }

    @Test
    fun aSettingCountsInTelegram() {
        fun set(minutes: Int) {
            first(R.string.settings)
            press(word(R.string.settings_usual_length))
            choose(word(R.string.minutes, minutes))
            tap(R.string.preview)
            confirm()
            proves("say /settings", "$minutes min")
            tap(R.string.close)
        }
        set(15)
        set(45)                                                          // as before
    }

    @Test
    fun aSentenceInTheAssistant() {
        val name = named("Lute")
        made("$name every day at 1:05 PM for 5 minutes; none")
        first(R.string.assistant)
        ask("Cancel $name")
        see(word(R.string.not_saved_yet), name)
        proves("saved $name", "active daily 13:05")
        tap(R.string.cancel_it)
        see(word(R.string.saved_plain))
        proves("saved $name", "cancelled daily 13:05")
    }

    @Test
    fun changedInTelegramWhileTheCheckIsOpen() {
        val name = named("Sitar")
        made("$name every day at 1:30 PM for 5 minutes; none")
        open(name)
        tap(R.string.pause_it)
        see(word(R.string.not_saved_yet))
        made("Cancel $name", schedule = false)
        tap(R.string.confirm)
        see(word(R.string.t_changed))
        assertFalse("paused" in proves("saved $name", "cancelled daily 13:30"))
    }

    /** The service takes it and its answer is lost. Two taps, and then a question, make one schedule. */
    @Test
    fun aLostAnswerToConfirm() {
        val name = named("Drum")
        tap(R.string.add)
        write("$name on ${today.plusDays(10)} at 4:20 PM for 5 minutes; none")
        tap(R.string.preview)
        see(word(R.string.not_saved_yet))
        backend("lose preview.confirm")
        val press = checkNotNull(find(hasText(word(R.string.confirm)) and hasClickAction()).fetchSemanticsNode().config[SemanticsActions.OnClick].action)
        compose.runOnUiThread { press(); press() }
        see(word(R.string.unsure_saved))
        assertFalse("Confirm is still there", there(hasText(word(R.string.confirm)) and hasClickAction()))
        proves("saved $name", "active once 16:20")
        backend("found")
        tap(R.string.ask_now)
        see(word(R.string.saved_plain))
        assertEquals(1, "once 16:20".toRegex().findAll(backend("saved $name")).count())
    }

    /** The same, but the owner leaves: Today asks and says how it ended. */
    @Test
    fun todaySaysHowItEnded() {
        val name = named("Viola")
        tap(R.string.add)
        write("$name on ${today.plusDays(10)} at 4:30 PM for 5 minutes; none")
        tap(R.string.preview)
        see(word(R.string.not_saved_yet))
        backend("lose preview.confirm")
        tap(R.string.confirm)
        see(word(R.string.unsure_saved))
        back()
        see(word(R.string.unfinished_one, name))
        backend("found")
        until("how it ended", 40_000) { there(says(word(R.string.unfinished_saved, name))) }          // the phone asks less and less often
        press(word(R.string.unfinished_saved, name))
        gone(word(R.string.unfinished_saved, name))
        proves("saved $name", "active once 16:30")
    }

    @Test
    fun theBotIsStopped() {
        val name = named("Horn")
        val sentence = "$name on ${today.plusDays(10)} at 4:40 PM for 5 minutes; none"
        backend("bot off")
        try {
            tap(R.string.add)
            write(sentence)
            tap(R.string.preview)
            see(word(R.string.problem_bot_off))
            find(hasText(sentence)).assertExists()
        } finally { backend("bot on") }
        tap(R.string.preview)
        see(word(R.string.not_saved_yet))
        confirm()
        assertEquals(1, "once 16:40".toRegex().findAll(proves("saved $name", "active once 16:40")).count())
    }

    @Test
    fun theServiceGoesDuringTheForm() {
        val name = named("Flute")
        val sentence = "$name on ${today.plusDays(10)} at 4:50 PM for 5 minutes; none"
        tap(R.string.add)
        write(sentence)
        backend("api off")
        tap(R.string.preview)
        see(word(R.string.link_service_away), word(R.string.unsure_saved))                  // a sentence can save at once, as with a bill
        find(hasText(sentence)).assertExists()
        assertEquals("nothing", backend("saved $name"))
        backend("api on")
        until("the answer of the laptop", 40_000) { there(says(word(R.string.t_not_run))) }
        tap(R.string.preview)
        see(word(R.string.not_saved_yet))
        confirm()
        proves("saved $name", "active once 16:50")
    }

    // -- steps ----------------------------------------------------------------------------------------------------------
    private fun write(text: String) {
        find(hasSetTextAction()).performTextInput(text)
        closeKeyboard()
    }

    private fun confirm() {
        tap(R.string.confirm)
        see(word(R.string.saved_plain))
    }

    private fun made(sentence: String, schedule: Boolean = true) { backend("confirm " + (if (schedule) "Schedule " else "") + sentence) }

    /** From the list of all schedules, as it is now on the laptop. */
    private fun open(name: String) {
        first(R.string.calendar)
        tap(R.string.all_schedules)
        refresh()
        press(name)
    }

    /** Typed: the clock face has no words. The fields of the dialog are the last two on the screen. */
    private fun time(hour: Int, minute: Int, half: String) {
        tap(R.string.pick_time)
        tap(R.string.type_instead)
        val fields = compose.onAllNodes(hasSetTextAction())
        until("the two fields of the clock") { fields.fetchSemanticsNodes().size >= 2 }
        val last = fields.fetchSemanticsNodes().size - 1
        fields[last].performTextReplacement("$minute")
        fields[last - 1].performTextReplacement("$hour")
        find(SemanticsMatcher(half) { node -> node.config.getOrNull(SemanticsProperties.Text).orEmpty().any { it.text.replace(".", "").equals(half, true) } } and hasClickAction()).performClick()          // also "p.m."
        tap(R.string.done_choosing)
        gone(word(R.string.settings_cancel))
    }
}
