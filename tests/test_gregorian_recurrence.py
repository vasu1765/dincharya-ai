"""Offline Gregorian arithmetic, deterministic intake and release-boundary regressions."""
from datetime import date, datetime, timedelta
from random import Random
import unittest
from unittest.mock import patch

from dincharya.daily_review import IST
from dincharya.gregorian import GregorianRecurrence
from dincharya.gregorian_intent import gregorian_request, parse_gregorian
from dincharya.lunar_intent import Clarify
from dincharya.preference_review import PreferenceSnapshot


def d(value):
    return date.fromisoformat(value)


class CalendarArithmeticTests(unittest.TestCase):
    def test_clamp_reuses_anchor_and_deduplicates_selected_dates(self):
        rule=GregorianRecurrence(d("2028-01-31"),"month",month_days=(31,31),last_day=True,invalid_date="clamp",count=4)
        self.assertEqual(rule.dates(d("2028-01-01"),d("2028-06-01")),tuple(map(d,(
            "2028-01-31","2028-02-29","2028-03-31","2028-04-30"))))
        self.assertEqual(GregorianRecurrence.from_payload(rule.as_payload()),rule)

    def test_leap_centuries_and_versioned_yearly_policy(self):
        for year, leap in ((1900,False),(2000,True),(2100,False),(2400,True)):
            anchor=d(f"{year-4}-02-29")
            skip=GregorianRecurrence(anchor,"year",4,invalid_date="skip")
            clamp=GregorianRecurrence(anchor,"year",4,invalid_date="clamp")
            self.assertEqual(skip.first(date(year,1,1)),date(year if leap else year+4,2,29))
            self.assertEqual(clamp.first(date(year,1,1)),date(year,2,29 if leap else 28))

    def test_week_phase_crosses_iso_new_year(self):
        rule=GregorianRecurrence(d("2026-12-30"),"week",2,weekdays=(4,0,4),until=d("2027-01-15"))
        self.assertEqual(rule.dates(d("2026-12-28"),d("2027-01-16")),tuple(map(d,(
            "2027-01-01","2027-01-11","2027-01-15"))))

    def test_absent_fifth_skips_and_count_survives_window_shift(self):
        rule=GregorianRecurrence(d("2027-01-01"),"month",ordinal_weekdays=((5,0),(5,0)),count=3)
        values=rule.dates(d("2027-01-01"),d("2028-01-01"))
        self.assertEqual(values,tuple(map(d,("2027-03-29","2027-05-31","2027-08-30"))))
        self.assertEqual(rule.dates(d("2027-06-01"),d("2028-01-01")),values[2:])
        self.assertIsNone(rule.first(d("2027-09-01")))

    def test_sparse_future_and_impossible_month_phase(self):
        rule=GregorianRecurrence(d("2028-02-29"),"year",28,invalid_date="skip")
        self.assertEqual(rule.dates(d("2029-01-01"),d("2030-01-01")),())
        self.assertEqual(rule.first(d("2029-01-01")),d("2056-02-29"))
        with self.assertRaisesRegex(ValueError,"no representable"):
            GregorianRecurrence(d("2000-02-01"),"month",12,month_days=(31,),invalid_date="skip")
        with self.assertRaisesRegex(ValueError,"at most 401"):
            rule.dates(d("2029-01-01"),d("2031-01-01"))

    def test_invalid_and_incompatible_payloads(self):
        for options in ({"interval":True},{"interval":3661},{"weekdays":(0,)},{"count":0},
                        {"count":20,"until":d("2028-01-01")},{"until":d("2025-01-01")},
                        {"invalid_date":"clamp"},{"month_days":(32,)},{"last_day":"true"}):
            with self.subTest(options=options), self.assertRaises(ValueError):
                GregorianRecurrence(d("2026-01-01"),"day",**options)

    def test_partition_and_reference_predicate(self):
        rng=Random(331)
        origin=d("1999-12-11")
        for _ in range(100):
            anchor=origin+timedelta(days=rng.randrange(500))
            span=rng.randrange(10,401)
            limit=rng.choice((None,rng.randrange(1,40)))
            interval=rng.randrange(1,10)
            weekdays=tuple(rng.sample(range(7),rng.randrange(1,8)))
            monday=anchor-timedelta(days=anchor.weekday())
            last=anchor+timedelta(days=span)
            cut=anchor+timedelta(days=rng.randrange(span))
            rule=GregorianRecurrence(anchor,"week",interval,weekdays,count=limit)
            all_days=(anchor+timedelta(days=n) for n in range(span+1))
            expected=tuple(x for x in all_days if x.weekday() in weekdays and ((x-monday).days//7)%interval==0)
            full=rule.dates(anchor,last)
            self.assertEqual(full,expected[:limit])
            self.assertEqual(full,rule.dates(anchor,cut)+rule.dates(cut+timedelta(days=1),last))
            self.assertEqual(full,rule.dates(anchor,last))


class DeterministicIntakeTests(unittest.TestCase):
    now=datetime(2027,1,4,8,tzinfo=IST)

    def parse(self, text):
        self.assertTrue(gregorian_request(text),text)
        return parse_gregorian(text,self.now.date(),self.now)[2]["desired"]["recurrence_rule"]

    def test_intervals_and_aliases(self):
        for wording,unit,interval in (("every 3 days","day",3),("every seven days","day",7),
            ("fortnightly","week",2),("monthly","month",1),
            ("every two months","month",2),("quarterly","month",3),("half-yearly","month",6),("every 3 years","year",3)):
            with self.subTest(wording=wording):
                rule=self.parse(f"Schedule review {wording} at 09:00; starting 2027-01-04")
                self.assertEqual((rule["gregorian"]["unit"],rule["interval_count"]),(unit,interval))

    def test_selectors_and_limits(self):
        self.assertEqual(self.parse("Schedule yoga weekdays at 7 AM")["gregorian"]["weekdays"],[0,1,2,3,4])
        self.assertEqual(self.parse("Schedule yoga weekends at 7 AM")["gregorian"]["weekdays"],[5,6])
        rule=self.parse("Schedule yoga every 3 weeks on Monday, Friday and Monday at 07:00; through 2027-03-20")
        self.assertEqual(rule["gregorian"]["weekdays"],[0,4])
        self.assertEqual(rule["gregorian"]["until"],"2027-03-20")
        rule=self.parse("Schedule yoga on the fifth Monday and last calendar day of every month at 18:00; for 5 occurrences")
        self.assertEqual(rule["gregorian"]["ordinal_weekdays"],[[5,0]])
        self.assertTrue(rule["gregorian"]["last_day"])
        self.assertEqual(rule["gregorian"]["count"],5)

    def test_clarification_and_legacy_boundaries(self):
        for text,expected in (("Schedule review bimonthly at 09:00","twice per month"),
            ("Schedule review monthly on day 31 at 09:00","clamp to month end"),
            ("Schedule yoga every 2 weeks on day 15 at 09:00","calendar-day"),
            ("Schedule yoga every 0 days at 09:00","interval must be"),
            ("Schedule review monthly at 09:00 for 5 times","scheduled occurrences"),
            ("Schedule review monthly at 09:00; until 2027-09-01; for 2 occurrences","either an inclusive end date")):
            with self.subTest(text=text), self.assertRaisesRegex(Clarify,expected):
                self.parse(text)
        for text in ("Schedule review every Friday at 09:00","Schedule review every year on 02-29 at 09:00",
                     "Schedule monthly report on 2027-02-01 at 09:00","Schedule dinner on the first floor at 20:00",
                     "Schedule puja every lunar month on Dashami at 09:00","Schedule puja monthly on Ekadashi at 09:00"):
            self.assertFalse(gregorian_request(text),text)

    def test_authenticated_update_time_keeps_a_replayed_anchor_stable_after_its_start_time(self):
        from dincharya.gregorian_intent import preview_gregorian
        stamp=datetime(2027,1,4,8,59,45,tzinfo=IST)
        update={"message":{"text":"Schedule review every 2 days at 09:00","date":int(stamp.timestamp()),
                           "chat":{"type":"private","id":101},"from":{"id":101,"is_bot":False}}}
        first=preview_gregorian(update,101,stamp)
        replay=preview_gregorian(update,101,stamp+timedelta(minutes=3))
        without_stamp=preview_gregorian({"message":{k:v for k,v in update["message"].items() if k!="date"}},
                                        101,stamp+timedelta(minutes=3))
        self.assertEqual(first,replay)
        self.assertNotEqual(first,without_stamp)

    def test_dispatcher_routes_monthly_before_provider_and_panchang(self):
        from test_m2_context_safe import make_review, say

        review=make_review()
        review.gregorian_recurrence=True
        text="Schedule rent review UAT on the 5th of every month at 9 AM"
        self.assertIsNone(review.model_candidate({"message":{"text":text}},self.now))
        with patch("dincharya.preference_review.load_preferences",return_value=PreferenceSnapshot(
                owner_scope="101",revision=0,settings={})):
            say(review,text)
        self.assertEqual(review.reserve_preview.call_args.args[2],"gregorian")
        payload=review.reserve_preview.call_args.args[0]["gregorian"]
        self.assertEqual(payload["month_days"],[5])

    def test_conflict_page_hash_binds_the_gregorian_summary(self):
        from experimental_stage1.disclosure.test_disclosure import CTX, NOW, SPAN, UUID_P, FakeRepo, FakeTransport, newdb
        from dincharya.conflict_disclosure_receipt import ApprovalRefused, Gateway, page_digest

        summary="Every 3 months on last Friday, anchored 2027-01-04, for 4 scheduled occurrences"
        heading=[summary]
        gateway=Gateway(FakeRepo(newdb(2)),FakeTransport(),describe_proposal=lambda _:heading[0])
        offer,pages=gateway.open_offer(offer_id="off-summary",proposal_id=UUID_P,proposal_revision=3,spans=[SPAN],
                                      expires_at=NOW+timedelta(minutes=5),**CTX)
        self.assertTrue(pages[0].startswith(summary+"\n\n"))
        self.assertEqual(offer.page_digests[1],page_digest(pages[0]))
        self.assertEqual(gateway.serve_pages(offer,pages,chat_id=11),[])
        origin=gateway.repo.get_offer(offer.offer_id).page_message_ids[1]
        self.assertEqual(gateway.page_text(offer.offer_id,1,message_id=origin,now=NOW,**CTX),pages[0])
        heading[0]=summary.replace("3 months","6 months")
        with self.assertRaisesRegex(ApprovalRefused,"page digest"):
            gateway.page_text(offer.offer_id,1,message_id=origin,now=NOW,**CTX)

    def test_labelled_conflict_heading_still_verifies_offers_issued_before_the_label(self):
        from experimental_stage1.disclosure.test_disclosure import CTX, NOW, SPAN, UUID_P, FakeRepo, FakeTransport, newdb
        from dincharya.conflict_disclosure_receipt import ApprovalRefused, Gateway
        from dincharya.recurring_intent import GREGORIAN_LABEL

        summary="Every 1 year on 10-20, anchored 2027-10-20, no end date"
        repo=FakeRepo(newdb(2))
        legacy=Gateway(repo,FakeTransport(),describe_proposal=lambda _:summary)
        offer,pages=legacy.open_offer(offer_id="off-legacy",proposal_id=UUID_P,proposal_revision=3,spans=[SPAN],
                                     expires_at=NOW+timedelta(minutes=5),**CTX)
        self.assertEqual(legacy.serve_pages(offer,pages,chat_id=11),[])
        origin=repo.get_offer(offer.offer_id).page_message_ids[1]
        upgraded=Gateway(repo,FakeTransport(),describe_proposal=lambda _:summary+GREGORIAN_LABEL,
                         legacy_describe_proposal=lambda _:summary)
        self.assertEqual(upgraded.page_text(offer.offer_id,1,message_id=origin,now=NOW,**CTX),pages[0])
        fresh,new_pages=upgraded.open_offer(offer_id="off-labelled",proposal_id=UUID_P,proposal_revision=3,spans=[SPAN],
                                            expires_at=NOW+timedelta(minutes=5),**CTX)
        self.assertTrue(new_pages[0].startswith(summary+" (Gregorian calendar)\n\n"))
        preview="Practice\nEvery year on 20 Oct (Gregorian calendar) · 20 Oct 2027 · 06:00 PM IST"
        held={}
        restartable=Gateway(repo,FakeTransport(),describe_proposal=lambda key:held.get(key,""),
                            legacy_describe_proposal=lambda _:"")
        held[UUID_P]=preview
        offer2,pages2=restartable.open_offer(offer_id="off-preview",proposal_id=UUID_P,proposal_revision=3,spans=[SPAN],
                                             expires_at=NOW+timedelta(minutes=5),**CTX)
        self.assertTrue(pages2[0].startswith(preview+"\n\n"))
        self.assertEqual(restartable.serve_pages(offer2,pages2,chat_id=11),[])
        origin2=repo.get_offer(offer2.offer_id).page_message_ids[1]
        self.assertEqual(restartable.page_text(offer2.offer_id,1,message_id=origin2,now=NOW,**CTX),pages2[0])
        held.clear()  # after a restart the in-memory heading is gone: the offer fails closed
        with self.assertRaisesRegex(ApprovalRefused,"page digest"):
            restartable.page_text(offer2.offer_id,1,message_id=origin2,now=NOW,**CTX)
        tampered=Gateway(repo,FakeTransport(),describe_proposal=lambda _:summary.replace("10-20","10-21")+GREGORIAN_LABEL,
                         legacy_describe_proposal=lambda _:summary.replace("10-20","10-21"))
        with self.assertRaisesRegex(ApprovalRefused,"page digest"):
            tampered.page_text(offer.offer_id,1,message_id=origin,now=NOW,**CTX)
