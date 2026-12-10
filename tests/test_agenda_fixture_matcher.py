from datetime import date, timedelta
from unittest import TestCase

import test_release_2b_dispatch as dispatch_tests
from test_release_2b_dispatch import NOW, OWNER, BOT


class AgendaFixtureMatcherTest(TestCase):
    def setUp(self):
        fixture = dispatch_tests.DispatcherTest("test_local_create_reaches_existing_owner_review")  # reuse fixture only
        fixture.setUp()
        self.conn, self.is_overlap_lookup, self.OVERLAP_SQL = fixture.conn, fixture.is_overlap_lookup, fixture.OVERLAP_SQL

    def test_single_day_today_agenda_still_receives_fixture_rows(self):
        day = NOW.date()
        sql = "SELECT * FROM beta.ui_agenda_v2(%s,%s,%s,%s,%s)"
        rows = self.conn.execute(sql, (OWNER, BOT, day, day, True)).fetchall()
        self.assertEqual([r[0] for r in rows], ["First fixture", "Second fixture"])
        # Same shape as overlap but a different call (include flag True, other SQL text) is not swallowed.
        other = self.conn.execute("SELECT * FROM beta.ui_agenda(%s,%s,%s,%s,%s)", (OWNER, BOT, day, day, False)).fetchall()
        self.assertEqual([r[0] for r in other], ["Later fixture"])
        # A single-day v2 call with the same parameter shape but other SQL text is not the overlap lookup.
        lookalike = self.conn.execute("SELECT * FROM beta.ui_agenda_v2(%s,%s,%s,%s,%s) /* today */",
                                      (OWNER, BOT, day, day, False)).fetchall()
        self.assertEqual([r[0] for r in lookalike], ["Later fixture"])

    def test_overlap_lookup_receives_no_rows(self):
        day = NOW.date() + timedelta(days=1)
        rows = self.conn.execute("SELECT * FROM beta.ui_agenda_v2(%s,%s,%s,%s,%s)",
                                 (OWNER, BOT, day - timedelta(days=1), day, False)).fetchall()
        self.assertEqual(rows, [])

    def test_matcher_is_exact(self):
        # Overlap window: the preceding day through the proposed day, or the next day for an overnight interval.
        sql = self.OVERLAP_SQL
        day = date(2026, 12, 1)
        before, after = day - timedelta(days=1), day + timedelta(days=1)
        self.assertTrue(self.is_overlap_lookup(sql, (OWNER, BOT, before, day, False)))
        self.assertTrue(self.is_overlap_lookup(sql, (OWNER, BOT, before, after, False)))
        self.assertFalse(self.is_overlap_lookup(sql, (OWNER, BOT, before, day, True)))
        self.assertFalse(self.is_overlap_lookup(sql, (OWNER, BOT, day, day, False)))
        self.assertFalse(self.is_overlap_lookup(sql, (OWNER, BOT, before, after + timedelta(days=1), False)))
        self.assertFalse(self.is_overlap_lookup(sql, (OWNER + 1, BOT, before, day, False)))
        self.assertFalse(self.is_overlap_lookup(sql + " ", (OWNER, BOT, before, day, False)))
