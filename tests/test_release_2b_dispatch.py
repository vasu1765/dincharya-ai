from concurrent.futures import Future
from datetime import date, datetime, time, timedelta, timezone
import json
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import MagicMock, Mock, patch
from uuid import uuid4

from dincharya.daily_live import LiveReview, dispatch
from dincharya.intent_model import FIELDS, Uninterpretable, parse
from dincharya.personal_recorded import Recorder, dispatch_recorded

NOW = datetime(2026, 11, 28, 21, 15, tzinfo=timezone.utc)
OWNER, BOT = 901, 902


class DispatcherTest(TestCase):
    def setUp(self):
        self.approval = SimpleNamespace(owner=OWNER, bot=BOT, profile="daily", start=0)
        self.conn = Mock(autocommit=True,transaction=MagicMock())
        self.preferences = {}
        self.calls = []
        self.target = uuid4()
        self.next = 0
        self.record = Recorder(OWNER, BOT)
        self.lookup = Mock(return_value={"text":"Delhi · Māsa, Paksha and Tithi", "context":None})
        self.recurrence = Mock(return_value={"status":"unqualified"})
        self.conn.execute.side_effect = self.query
        self.review = LiveReview(self.conn, "fixture-"*5, self.approval, self.record, self.lookup, self.recurrence)

    OVERLAP_SQL = "SELECT * FROM beta.ui_agenda_v2(%s,%s,%s,%s,%s)"  # as issued by Review.overlaps

    def is_overlap_lookup(self, sql, params):
        """Exact overlap-lookup call: Review.overlaps SQL text and (owner, bot, day, day or day+1, False)."""
        return (sql == self.OVERLAP_SQL and isinstance(params, tuple) and len(params) == 5
                and params[:2] == (OWNER, BOT) and (params[3] - params[2]).days in (0, 1) and params[4] is False)

    def query(self, sql, params=None):
        self.calls.append((sql, params))
        result = Mock()
        if "current_database" in sql:
            result.fetchone.return_value = LiveReview.database_identity
        elif "ui_preferences" in sql:
            result.fetchone.return_value = (self.target,0,self.preferences)
        elif "ui_draft_preference" in sql:
            result.fetchone.return_value = (self.target,uuid4())
        elif "ui_decide_preference" in sql:
            result.fetchone.return_value = ("applied",)
        elif "ui_bind_preferences" in sql:
            pass
        elif "to_regprocedure('beta.ui_single_date_changes" in sql:
            result.fetchone.return_value = (False,)
        elif "ui_reply" in sql:
            result.fetchone.return_value = (uuid4(),)
        elif "ui_finish" in sql:
            result.fetchone.return_value = (True,)
        elif self.is_overlap_lookup(sql, params):  # overlap lookup: no existing appointments
            result.fetchall.return_value = []
        elif "ui_agenda" in sql:
            result.fetchall.return_value = [
                ("First fixture", NOW-timedelta(minutes=5)), ("Second fixture", NOW+timedelta(hours=1)),
            ] if params[-1] else [("Later fixture", NOW+timedelta(days=1))]
        elif "ui_rule_page" in sql:
            result.fetchall.return_value = [
                (self.target, 8, "Fixture "+str(n), "weekly", date(2026, 11, 29), time(7),
                 [60, 0], NOW+timedelta(days=1),None,100) for n in range(3)
            ]
        elif "ui_projection_conflicts" in sql:
            result.fetchone.return_value = (0,)
        elif "ui_status" in sql:
            result.fetchone.return_value = (0, 0, 0)
        elif "ui_is_lunar" in sql:
            result.fetchone.return_value = (False,)
        elif "ui_change_revision" in sql:
            result.fetchone.return_value = (self.target, uuid4(), "Rule fixture")
        elif "beta.ui_draft(" in sql or "beta.ui_draft_v2(" in sql:
            result.fetchone.return_value = (uuid4(), uuid4())
        elif "ui_draft_monthly_dashami" in sql:
            result.fetchone.return_value = (self.target, uuid4(), date(2027,1,2))
        elif "ui_matching_lunar_profiles" in sql:
            result.fetchall.return_value = getattr(self,"profiles",[])
        elif "ui_draft_lunar_pair" in sql:
            result.fetchone.return_value = getattr(self,"pair",None)
        elif "ui_lunar_preview_source" in sql:
            result.fetchone.return_value = ("algorithm",)
        elif "ui_draft_generic_lunar" in sql:
            result.fetchone.return_value = (self.target,uuid4(),date(2026,12,2),date(2027,1,2),
                                             "monthly · purnimanta · Tithi ordinal 14",4)
        elif "ui_draft_lunar" in sql:
            result.fetchone.return_value = (self.target, uuid4())
        else:
            raise AssertionError("Unexpected SQL operation")
        return result

    def update(self, text):
        self.next += 1
        return dict(update_id=self.next, message={
            "date":int(NOW.timestamp()), "from":{"id":OWNER,"is_bot":False},
            "chat":{"id":OWNER,"type":"private"}, "text":text,
        })

    def route(self, text, *, bypass_provider=True):
        interpret = Mock()
        dispatch(self.review,SimpleNamespace(approval=self.approval),self.update(text),NOW,Mock(),
                 interpret if bypass_provider else None)
        interpret.offer.assert_not_called()
        return self.record.messages[max(self.record.messages)]["text"]

    def callback(self, data, message, *, owner=OWNER, now=NOW):
        self.next += 1
        return dispatch_recorded(self.review,{"update_id":self.next,"callback_query":{
            "id":"fixture", "from":{"id":owner,"is_bot":False}, "message":message, "data":data,
        }},now)

    def test_local_create_reaches_existing_owner_review(self):
        answer = self.route("Book a meeting every Monday at 10 AM")
        self.assertIn("a meeting", answer)
        self.assertIn("Every Monday", answer)
        drafts = [params for sql, params in self.calls if "beta.ui_draft(" in sql]
        self.assertEqual(len(drafts), 1)
        self.assertEqual(drafts[0][3:5], ("a meeting", "weekly"))
        self.assertFalse(any("ui_decide" in sql for sql, _ in self.calls))

    def test_duration_create_reaches_versioned_owner_preview(self):
        answer = self.route("Schedule Class tomorrow from 06:00 to 07:15; 15 minutes before")
        self.assertIn("6:00 AM to 7:15 AM (IST) · 1 hour 15 min", answer)
        self.assertIn("15 min before", answer)
        calls = [params for sql, params in self.calls if "beta.ui_draft_v2(" in sql]
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0][-2:], ([15], 75))
        self.assertFalse(any("ui_decide" in sql for sql, _ in self.calls))

    def test_non_affirmative_changes_never_reach_model_or_draft(self):
        for phrase in ("Don't schedule yoga tomorrow", "Can I schedule yoga every Monday?",
                       "If I cancel the meeting, what happens?", "kal yoga schedule mat karo"):
            with self.subTest(phrase=phrase):
                answer = self.route(phrase)
                self.assertRegex(answer, "state explicitly|Nothing was drafted")
        self.assertFalse(any("draft" in sql or "ui_change_revision" in sql for sql, _ in self.calls))

    def test_local_lunar_recognition_preserves_qualification_gate(self):
        answer = self.route("Schedule yoga every Ekadashi at 6 AM")
        self.assertIn("first date", answer.lower())
        self.assertFalse(any("draft" in sql for sql, _ in self.calls))

    def test_generic_lunar_preserves_review_route_and_duration(self):
        profile = "a" * 64
        answer = self.route(f"/lunar-rule {profile} auto 11:00 Synthetic; duration 60; 15 minutes before")
        self.assertIn("scheduled automatically until",answer)
        self.assertIn("· 1 hour",answer)
        self.assertIn("4 uncertain dates are left out",answer)
        self.assertEqual([params for sql,params in self.calls if "ui_draft_generic_lunar" in sql],
                         [(OWNER,BOT,1,"Synthetic",profile,True,time(11),[15],60)])
        self.assertFalse(any("ui_decide" in sql or "beta.ui_draft(" in sql for sql,_ in self.calls))
        self.assertIn("Use /lunar-rule",self.route(f"/lunar-rule {profile} 11:00 Synthetic"))

    def test_approved_defaults_and_explicit_unset(self):
        self.preferences = {"default_duration":45,"reminder_offsets":[10],"language":"hi"}
        self.assertIn("45 min",self.route("Schedule Visit tomorrow at 7 AM"))
        self.assertIn("Reminders: none",self.route("Schedule Visit tomorrow at 8 AM; none; point"))
        drafts = [args for sql,args in self.calls if "beta.ui_draft" in sql]
        self.assertEqual(drafts[0][-2:],([10],45))
        self.assertEqual(drafts[1][-1],[])
        self.assertEqual(sum("ui_bind_preferences" in sql for sql,_ in self.calls),2)

    def test_settings_preview_and_callback_use_owner_fence(self):
        self.route("/settings set default_duration 45")
        preview = self.record.messages[1]
        button = preview["reply_markup"]["inline_keyboard"][0][0]["callback_data"]
        self.assertEqual(self.callback(button,preview,owner=OWNER+1),"denied")
        self.assertIn("Settings approved",self.callback(button,preview))
        self.assertFalse(any("beta.ui_draft(" in sql for sql,_ in self.calls))

    def test_natural_lunar_profile_and_multiturn(self):
        self.preferences = {"lunar_convention":"amanta","intercalation":"ordinary",
                            "default_duration":30,"reminder_offsets":[5]}
        self.profiles=[("a"*64,)]
        self.assertIn("first date",self.route("Schedule yoga every Krishna Dashami at 7 AM for one hour; 15 minutes before"))
        self.assertIn("· 1 hour",self.route("automatic"))
        drafts=[args for sql,args in self.calls if "ui_draft_generic_lunar" in sql]
        self.assertEqual(drafts[0][-2:],([15],60))
        self.assertNotIn("a"*64,self.record.messages[max(self.record.messages)]["text"])

    def test_both_pakshas_use_one_preview_and_preserve_preferences(self):
        self.preferences = {"lunar_convention":"amanta","intercalation":"ordinary",
                            "repeat_policy":"last","default_duration":30,"reminder_offsets":[15]}
        self.pair=(self.target,uuid4(),date(2026,12,2),date(2026,12,16),
                   date(2026,12,1),date(2027,1,4),2)
        answer=self.route("Schedule a yoga session every Ekadashi at 6 AM for one hour")
        self.assertIn("first date in each Paksha",answer)
        self.assertIn("Both Pakshas".lower(),self.route("first").lower())
        preview=self.record.messages[max(self.record.messages)]
        self.assertIn("yoga session",preview["text"])
        self.assertIn("First Shukla date:",preview["text"])
        self.assertIn("First Krishna date:",preview["text"])
        self.assertIn("· 1 hour",preview["text"])
        self.assertIn("15 min before",preview["text"])
        self.assertIn("Only the first date in each Paksha is scheduled.",preview["text"])
        self.assertIn("Checked dates begin on 1 December 2026.",preview["text"])
        self.assertIn("2 uncertain dates are left out.",preview["text"])
        self.assertEqual([params[3:] for sql,params in self.calls if "ui_draft_lunar_pair" in sql],
            [("yoga session","monthly",11,None,"amanta","ordinary","last",
              "explicit_rule",False,time(6),[15],60)])
        self.assertFalse(any("ui_draft_generic_lunar" in sql or "ui_decide" in sql for sql,_ in self.calls))
        self.assertEqual(len(preview["reply_markup"]["inline_keyboard"]),1)
        self.assertTrue(any("ui_bind_preferences" in sql for sql,_ in self.calls))

    def test_pair_without_unique_coverage_has_no_approval_button(self):
        self.preferences = {"lunar_convention":"amanta","intercalation":"ordinary"}
        self.route("Schedule yoga every Ekadashi at 6 AM")
        self.assertIn("no checked dates",self.route("automatic"))
        self.assertFalse(self.record.messages[max(self.record.messages)]["reply_markup"])
        self.assertFalse(any("ui_bind_preferences" in sql for sql,_ in self.calls))
        self.assertIn("first date",self.route("Schedule puja every Shukla Purnima at 6 AM"))
        self.assertIn("no checked dates",self.route("automatic"))
        self.assertFalse(any("ui_draft_generic_lunar" in sql for sql,_ in self.calls))

    def test_pair_preserves_explicit_silent_point(self):
        self.preferences={"lunar_convention":"amanta","intercalation":"ordinary",
                          "default_duration":30,"reminder_offsets":[15]}
        self.pair=(self.target,uuid4(),date(2026,12,2),date(2026,12,16),
                   date(2026,12,1),date(2027,1,4),0)
        self.route("Schedule yoga every Ekadashi at 6 AM; none; point")
        self.assertIn("Reminders: none",self.route("automatic"))
        args=[args for sql,args in self.calls if "ui_draft_lunar_pair" in sql][-1]
        self.assertEqual(args[-4:],(True,time(6),[],None))

    def test_pair_replay_with_no_ticket_emits_no_second_preview(self):
        self.preferences = {"lunar_convention":"amanta","intercalation":"ordinary"}
        self.pair=(self.target,None,date(2026,12,2),date(2026,12,16),
                   date(2026,12,1),date(2027,1,4),0)
        self.route("Schedule yoga every Ekadashi at 6 AM")
        count=len(self.record.messages)
        self.route("automatic")
        self.assertEqual(len(self.record.messages),count)

    def test_existing_exact_profile_draft_entry_point_keeps_review_contract(self):
        from dincharya.preference_review import load_preferences

        result = self.review.generic_lunar_draft(77,"a"*64,"auto",time(6),"Lunar fixture",None,[0,60],
                                                 load_preferences(self.review,77))
        self.assertEqual(result,"preview")
        self.assertIn("scheduled automatically until",self.record.messages[1]["text"])
        [args] = [args for sql,args in self.calls if "ui_draft_generic_lunar" in sql]
        self.assertEqual(args[2:],(77,"Lunar fixture","a"*64,True,time(6),[0,60],None))

    def test_lunar_ambiguity_and_unauthorized_are_withheld(self):
        self.preferences={"lunar_convention":"purnimanta","intercalation":"ordinary"}
        self.profiles=[("a"*64,),("b"*64,)]
        self.assertIn("first date",self.route("Schedule yoga every Krishna Dashami at 6 AM"))
        self.assertIn("no checked dates",self.route("automatic"))
        self.assertFalse(any("ui_draft_generic_lunar" in sql for sql,_ in self.calls))
        request=self.update("Schedule puja every Shukla Purnima at 6 AM")
        request["message"]["from"]["id"]=OWNER+10
        dispatch(self.review,SimpleNamespace(approval=self.approval),request,NOW,Mock(),Mock())
        self.assertFalse(any("ui_draft_generic_lunar" in sql for sql,_ in self.calls))

    def test_natural_lunar_explicit_policies_override_preferences(self):
        self.preferences={"lunar_convention":"amanta","intercalation":"adhika",
                          "repeat_policy":"first","default_duration":30,"reminder_offsets":[5]}
        self.profiles=[("a"*64,)]
        self.assertIn("first date",self.route(
            "Schedule puja every Shukla Purnima at 6 AM purnimanta ordinary review; none; point"))
        self.route("automatic")
        lookup=[args for sql,args in self.calls if "ui_matching_lunar_profiles" in sql][-1]
        self.assertEqual(lookup[5:8],("purnimanta","ordinary","review"))
        drafts=[args for sql,args in self.calls if "ui_draft_generic_lunar" in sql]
        self.assertEqual(drafts[0][-2:],([],None))

    def test_actual_owner_phrases_and_equivalent_slash_commands(self):
        rows={
            "/today": ("What's my schedule today?", "What do I have planned for today?",
                       "Are there any appointments scheduled for today?", "आज मेरी दिनचर्या क्या है?",
                       "Aaj mera schedule kya hai?"),
            "/tomorrow": ("What is scheduled for tomorrow?",),
            "/upcoming": ("What are my upcoming appointments?", "What have I planned for the next seven days?"),
            "/rules": ("What recurring activities have I scheduled?",),
            "/date": ("What's the date today?", "What’s today’s date?"),
            "/help": ("How do I use Dincharya?",),
            "/status": ("Show reminder status",),
        }
        for command, variants in rows.items():
            expected=self.route(command)
            for phrase in variants:
                with self.subTest(phrase=phrase):
                    self.assertEqual(self.route(phrase),expected)
        self.lookup.assert_not_called()
        self.assertIn("29 November 2026",self.route("What's the date today?"))
        for phrase in ("What's the tithi today?", "Tell me today’s Panchang.", "/panchang"):
            self.assertIn("Māsa",self.route(phrase))
            self.lookup.assert_called_with("2026-11-29",False)

    def test_agenda_groups_and_marks_elapsed_as_time_only(self):
        text=self.route("/today")
        self.assertEqual(text.count("Sun, 29 Nov"),1)
        self.assertIn("First fixture (over)",text)
        self.assertNotIn("Second fixture (over)",text)
        with patch.object(self, "is_overlap_lookup", return_value=False):    # the week is read one day at a time too
            self.assertIn("Mon, 30 Nov",self.route("/upcoming"))
        self.assertFalse(any("draft" in sql for sql,_ in self.calls))

    def test_provider_result_is_signed_and_restricted_to_read_route(self):
        request=self.update("Give me the current itinerary")
        interp=Mock()
        job=Future()
        job.set_result(parse(json.dumps(dict.fromkeys(FIELDS,"")|{"kind":"agenda_today"})))
        interp.offer.return_value=job
        pending=dispatch(self.review,SimpleNamespace(approval=self.approval),request,NOW,Mock(),interp)
        self.assertEqual(pending[0],job)
        self.review.model_result(request,job,NOW)
        self.assertIn("First fixture",self.record.messages[1]["text"])
        for intent in ({"kind":"agenda_today","title":"Schedule"},
                       {"kind":"approve"}, {"kind":"agenda_today","sql":"SELECT 1"}):
            with self.assertRaises(Uninterpretable):
                parse(json.dumps(dict.fromkeys(FIELDS,"")|intent))
        self.lookup.assert_not_called()

    def test_rule_actions_bind_owner_origin_and_revision(self):
        self.assertIn("page 17 of 17",self.route("/rules 17"))
        message=self.record.messages[1]
        modify,cancel=[b["callback_data"] for b in message["reply_markup"]["inline_keyboard"][0]]
        self.assertNotIn(str(self.target),message["text"])
        self.assertEqual(self.callback(cancel,message,owner=OWNER+1),"denied")
        self.assertEqual(self.callback(cancel,message|{"message_id":7}),"denied")
        self.assertEqual(self.callback(cancel,message,now=NOW+timedelta(minutes=16)),"denied")
        self.assertIn("Replace with Schedule",self.callback(modify,message))
        self.assertEqual(self.callback(modify,message),"denied")
        self.assertIn("Replace Rule fixture",self.route("Replace with Schedule Class tomorrow at 7 AM; none"))
        self.assertEqual(self.callback(cancel,message),"preview")
        self.assertEqual(self.callback(cancel,message),"denied")
        changes=[params for sql,params in self.calls if "ui_change_revision" in sql]
        self.assertEqual([(p[3],p[4],p[5]) for p in changes],[(self.target,8,"replace"),(self.target,8,"cancel")])
        self.assertFalse(any("ui_decide" in sql for sql,_ in self.calls))

    def test_expired_or_missing_replace_context_never_creates_a_new_rule(self):
        text=self.route("Replace with Schedule Class tomorrow at 7 AM; none")
        self.assertIn("choose Modify again",text)
        self.assertFalse(any("draft" in sql or "ui_change_revision" in sql for sql,_ in self.calls))

    def test_lunar_outcomes_require_review_and_passed_annual_offers_next_year(self):
        self.review.context=(NOW.timestamp()+300,{"basis":{"purnimanta":{
            "month":"margashirsha","intercalation":"ordinary","convention":"purnimanta",
            "paksha":"krishna","tithi":10,"birth_basis":"instant",
        }}})
        for status,label in (("skipped","not present at any sunrise"),("repeated","two sunrises"),("unqualified","No checked Delhi date"),
                             ("ambiguous","too close to call")):
            self.recurrence.return_value={"status":status}
            self.assertIn(label,self.route("Remind me on this tithi this year at 7 AM",bypass_provider=False))
        self.recurrence.return_value={"status":"qualified","candidate":{
            "day":"2026-11-28","rule":"fixture-key","month_kind":"ordinary",
        }}
        self.assertIn("already passed",self.route("Remind me on this tithi this year at 7 AM",bypass_provider=False))
        self.assertFalse(any("draft" in sql for sql,_ in self.calls))
        self.assertIn("Every month on Krishna Dashami",self.route("Remind me on this tithi every month at 7 AM"))
        self.recurrence.return_value["candidate"]["day"]="2027-11-23"
        self.assertIn("2027 only",self.route("Remind me on this tithi next year at 7 AM",bypass_provider=False))
        self.assertEqual(self.recurrence.call_args.args[1],2027)
        self.assertFalse(any("ui_decide" in sql for sql,_ in self.calls))

    def historical_turn(self, text, now):
        update = self.update(text)
        update["message"]["date"] = int(now.timestamp())
        dispatch_recorded(self.review, update, now)
        return self.record.messages[max(self.record.messages)]

    def historical_dashami(self, now, basis="instant"):
        clock = " at 4:30 AM" if basis == "instant" else ""
        self.lookup.return_value = {"text": "Delhi · Krishna Dashami", "context": {
            "day": "2023-12-07", "clock": "04:30" if clock else None, "basis": {"purnimanta": {
                "month": "margashirsha", "intercalation": "ordinary", "convention": "purnimanta",
                "paksha": "krishna", "tithi": 10, "birth_basis": basis,
            }},
        }}
        self.historical_turn(f"What was the Tithi on 7 December 2023{clock} in Delhi?", now)

    @staticmethod
    def dashami_candidate(day):
        return {"status": "qualified", "candidate": {"day": day,
                "rule": "margashirsha-purnimanta-krishna-10", "month_kind": "ordinary"}}

    def test_pan14_elapsed_annual_preserves_the_historical_instant(self):
        now = datetime.fromisoformat("2026-12-12T09:00:00+05:30")
        self.preferences = {"reminder_offsets": [15, 0]}
        self.historical_dashami(now)
        self.recurrence.side_effect = [self.dashami_candidate("2026-12-03"),
                                       self.dashami_candidate("2027-11-23")]
        message = self.historical_turn('Remind me "Anniversary" every year at 7 AM; Purnimanta; ordinary; review', now)
        self.assertIn("Every year", message["text"])
        self.assertIn("23 Nov 2027", message["text"])
        rule = {"birth_basis": "instant", "convention": "purnimanta", "month": "margashirsha",
                "paksha": "krishna", "tithi": 10, "intercalation": "ordinary", "repeated": "review"}
        self.assertEqual([call.args for call in self.recurrence.call_args_list], [(rule, 2026), (rule, 2027)])
        [draft] = [params for sql, params in self.calls if "beta.ui_draft_lunar(" in sql]
        self.assertEqual(draft[3:], ("Anniversary", date(2027, 11, 23), time(7), [0, 15],
                         "margashirsha-purnimanta-krishna-10", "ordinary", True, "instant", "review"))
        self.assertEqual(len(message["reply_markup"]["inline_keyboard"][0]), 2)
        self.assertFalse(any("ui_decide" in sql for sql, _ in self.calls))

    def test_pan14_same_day_clock_and_explicit_next_year(self):
        now = datetime.fromisoformat("2026-12-03T07:00:00+05:30")
        self.historical_dashami(now, "sunrise")
        self.recurrence.side_effect = [self.dashami_candidate("2026-12-03"),
                                       self.dashami_candidate("2027-11-23")]
        message = self.historical_turn("Remind me on this tithi every year at 7 AM; Purnimanta; ordinary; review", now)
        self.assertIn("Every year", message["text"])
        self.assertIn("sunrise", message["text"])
        self.historical_dashami(now, "sunrise")
        self.recurrence.side_effect = [self.dashami_candidate("2027-11-23")]
        message = self.historical_turn("Remind me on this tithi next year at 7 AM; Purnimanta; ordinary; review", now)
        self.assertIn("2027 only", message["text"])
        drafts = [params for sql, params in self.calls if "beta.ui_draft_lunar(" in sql]
        self.assertEqual([args[-3:] for args in drafts], [(True, "sunrise", "review"), (False, "sunrise", "review")])

    def test_pan14_future_start_and_year_boundary(self):
        cases = (
            ("2026-12-03T06:59:59+05:30", ["2026-12-03"], [2026], "3 Dec 2026"),
            ("2026-12-31T23:50:00+05:30", ["2026-12-03", None, "2028-01-05"], [2026, 2027, 2028], "5 Jan 2028"),
        )
        for instant, results, years, expected in cases:
            with self.subTest(instant=instant):
                now = datetime.fromisoformat(instant)
                self.historical_dashami(now)
                self.recurrence.reset_mock()
                self.recurrence.side_effect = [self.dashami_candidate(day) if day else {"status": "unqualified"}
                                               for day in results]
                message = self.historical_turn('Remind me "Test annual" every year at 7 AM', now)
                self.assertIn(expected, message["text"])
                self.assertEqual([c.args[1] for c in self.recurrence.call_args_list], years)

    def test_pan14_guarded_repeated_unavailable_and_outside_horizon(self):
        now = datetime.fromisoformat("2026-12-12T09:00:00+05:30")
        cases = (
            ({"status": "repeated"}, "two sunrises"),
            ({"status": "ambiguous"}, "too close to call"),
            ({"status": "skipped"}, "not present at any sunrise"),
            (self.dashami_candidate("2028-11-12"), "more than 400 days away"),
        )
        for disposition, expected in cases:
            with self.subTest(disposition=disposition):
                self.historical_dashami(now)
                self.recurrence.side_effect = [self.dashami_candidate("2026-12-03"), disposition]
                message = self.historical_turn('Remind me "Test annual" every year at 7 AM', now)
                self.assertIn(expected, message["text"])
                self.assertFalse(message["reply_markup"])
        self.historical_dashami(now)
        self.recurrence.side_effect = None
        self.recurrence.return_value = {"status": "unqualified"}
        self.assertIn("No checked date is available in the next 400 days", self.historical_turn(
            'Remind me "Test annual" every year at 7 AM', now)["text"])
        self.assertFalse(any("draft" in sql or "ui_decide" in sql for sql, _ in self.calls))

    def test_contextual_annual_fallback_uses_exact_admitted_rule(self):
        now = datetime.fromisoformat("2026-12-12T09:00:00+05:30")
        self.review.algorithm_provenance = True
        self.historical_dashami(now, "sunrise")
        self.profiles = [("a" * 64,)]
        message = self.historical_turn('Remind me "Test annual" every year at 7 AM; 15 minutes before', now)
        self.assertIn("reviewed astronomical calculation", message["text"])
        [lookup] = [args for sql, args in self.calls if "ui_matching_lunar_profiles" in sql]
        self.assertEqual(lookup[2:], ("annual", 25, "margashirsha", "purnimanta", "ordinary", "review", "sunrise", time(7)))
        [draft] = [args for sql, args in self.calls if "ui_draft_generic_lunar" in sql]
        self.assertEqual(draft[3:], ("Test annual", "a" * 64, True, time(7), [15], None))
        self.assertFalse(any("beta.ui_draft_lunar(" in sql or "ui_decide" in sql for sql, _ in self.calls))

    def test_annual_fallback_refuses_absent_ambiguous_and_exceptional_coverage(self):
        now = datetime.fromisoformat("2026-12-12T09:00:00+05:30")
        text = 'Remind me "Test annual" every year at 7 AM'
        for profiles, availability, direct, lookup in (
            ([], True, {"status": "unqualified"}, True),
            ([("a"*64,), ("b"*64,)], True, {"status": "unqualified"}, True),
            ([("a"*64,)], False, {"status": "unqualified"}, False),
            ([("a"*64,)], True, {"status": "no_occurrence"}, False),
            ([("a"*64,)], True, {"status": "ambiguous"}, False),
        ):
            with self.subTest(profiles=profiles, availability=availability, direct=direct):
                self.review.algorithm_provenance, self.profiles = availability, profiles
                self.recurrence.return_value = direct
                self.historical_dashami(now)
                self.calls.clear()
                reply = self.historical_turn(text, now)
                self.assertFalse(reply["reply_markup"])
                self.assertEqual(any("ui_matching_lunar_profiles" in sql for sql, _ in self.calls), lookup)
                self.assertFalse(any("draft" in sql or "ui_decide" in sql for sql, _ in self.calls))

    def test_annual_fallback_discloses_elapsed_year_and_prefers_future_direct_date(self):
        now = datetime.fromisoformat("2026-12-12T09:00:00+05:30")
        self.review.algorithm_provenance, self.profiles = True, [("a"*64,)]
        self.historical_dashami(now)
        self.recurrence.side_effect = [self.dashami_candidate("2026-12-03"), {"status": "unqualified"},
                                       {"status": "unqualified"}]
        text = 'Remind me "Test annual" every year at 7 AM'
        message = self.historical_turn(text, now)["text"]
        self.assertIn("The 2026 date has already passed.", message)
        self.assertIn("scheduled automatically until", message)
        self.assertIn("when the checked dates end", message)
        self.historical_dashami(now)
        self.calls.clear()
        self.recurrence.side_effect = [self.dashami_candidate("2026-12-03"), self.dashami_candidate("2027-11-23")]
        self.assertIn("only when their date is checked", self.historical_turn(text, now)["text"])
        self.assertFalse(any("ui_matching_lunar_profiles" in sql for sql, _ in self.calls))

    def test_pan15_exact_ordinary_intents_reproduce_unavailable_profiles(self):
        now = datetime.fromisoformat("2026-12-12T09:00:00+05:30")
        self.preferences = {"lunar_convention": "purnimanta", "intercalation": "ordinary", "reminder_offsets": [15]}
        for paksha, expected in (("", "I have no checked dates for that lunar schedule"),
                                 ("Shukla ", "I have no checked dates for that lunar schedule"),
                                 ("Krishna ", "I have no checked dates for that lunar schedule")):
            suffix = "; Purnimanta; ordinary; review" if paksha else ""
            self.historical_turn(f"Schedule UAT-M Yoga every {paksha}Ekadashi at 6 AM for 1 hour{suffix}", now)
            message = self.historical_turn("automatic future occurrences", now)
            self.assertIn(expected, message["text"])
            self.assertFalse(message["reply_markup"])
        self.assertEqual([args[3] for sql, args in self.calls if "ui_matching_lunar_profiles" in sql], [11, 26])
        self.assertFalse(any("ui_bind_preferences" in sql or "ui_decide" in sql for sql, _ in self.calls))

    def test_model_result_cannot_turn_nonaffirmative_or_unsupported_into_write(self):
        for text in ("Can I schedule yoga tomorrow?", "Schedule yoga tomorrow at 6 AM for one hour",
                     "Schedule yoga tomorrow at 6 AM in Mumbai"):
            with self.subTest(text=text):
                original = self.update(text)
                job = Future()
                job.set_result(parse(json.dumps(dict.fromkeys(FIELDS, "") | {
                    "kind": "civil_once", "title": "Yoga", "day": "tomorrow", "clock": "06:00"})))
                self.review.model_result(original, job, NOW)
                self.assertIn("didn’t understand", self.record.messages[max(self.record.messages)]["text"])
        self.assertFalse(any("beta.ui_draft(" in sql for sql, _ in self.calls))

    def test_model_cannot_convert_lunar_request_to_civil(self):
        original=self.update("Please make an appointment on this tithi")
        job=Future()
        job.set_result(parse(json.dumps(dict.fromkeys(FIELDS,"")|{
            "kind":"civil_once","title":"Fixture","day":"today","clock":"10:00"})))
        self.review.model_result(original,job,NOW)
        self.assertIn("didn’t understand",self.record.messages[1]["text"])
        self.assertFalse(any("draft" in sql for sql,_ in self.calls))

    def test_monthly_policy_is_confined_to_ordinary_dashami(self):
        self.review.context=(NOW.timestamp()+300,{"basis":{"amanta":{
            "month":"kartika","intercalation":"adhika","convention":"amanta",
            "paksha":"krishna","tithi":10,"birth_basis":"instant",
        }}})
        text=self.route("Remind me on this tithi every month at 7 AM; Amanta")
        self.assertIn("only repeat Krishna Dashami",text)
        self.assertFalse(any("draft" in sql for sql,_ in self.calls))

    def test_deterministic_routes_skip_model_with_pending_context(self):
        self.review.context=(NOW.timestamp()+300,{"day":"2023-12-06","basis":{"purnimanta":{
            "month":"margashirsha","intercalation":"ordinary","convention":"purnimanta",
            "paksha":"krishna","tithi":10,"birth_basis":"instant",
        }}})
        self.assertIn("What time",self.route("Remind me when this occurs this year"))
        self.recurrence.return_value={"status":"qualified","candidate":{
            "day":"2026-12-03","rule":"fixture-key","month_kind":"ordinary",
        }}
        self.assertIn("2026 only",self.route("5AM"))
        self.assertIn("activity",self.route("Schedule Ekadashi at 7 AM"))
        self.assertIn("Māsa",self.route("6 December 2023 Delhi"))

    def test_unresolved_passive_date_routes_once_only_with_interpreter(self):
        text="A robotics class is to be booked for 6th December 2027 at 7 PM."
        route=Mock()
        result=dispatch(self.review,SimpleNamespace(approval=self.approval),self.update(text),NOW,route)
        self.assertIsNone(result)
        self.lookup.assert_not_called()
        interpreter=Mock()
        pending=dispatch(self.review,SimpleNamespace(approval=self.approval),self.update(text),NOW,route,interpreter)
        self.assertIsNotNone(pending)
        interpreter.offer.assert_called_once_with(text,None)
        self.lookup.assert_not_called()

    def test_festival_comparison_is_neutral_and_read_only(self):
        choice=self.route("/observance janmashtami 2025")
        self.assertIn("Smarta (Drik Panchang): 15 August",choice)
        self.assertIn("Vaishnava (ISKCON Delhi): 16 August",choice)
        self.assertEqual(self.route("/observance janmashtami 2026").count("04 September"),1)
        self.assertIn("no checked date",self.route("/observance janmashtami 2028"))
        self.lookup.assert_not_called()
        self.assertFalse(any("draft" in sql for sql,_ in self.calls))
