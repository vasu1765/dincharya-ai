"""Offline REM-01 checks for rendering committed reminder rows."""
import unittest
from unittest.mock import Mock


OWNER, BOT = 101, 102


class ConfirmationRenderingTest(unittest.TestCase):
    """Offline guard: the reminder line follows the committed rows, not the preview."""

    def review(self, decision, reminders, personal=True):
        from dincharya.daily_review import Review

        class Personal(Review):
            decision_reminders = True

        conn = Mock(autocommit=True)
        calls = []

        def execute(statement, params=None):
            calls.append(statement)
            result = Mock()
            if "current_database" in statement:
                result.fetchone.return_value = Review.database_identity
            elif "ui_decide" in statement:
                result.fetchone.return_value = decision
            elif "ui_decision_reminders" in statement:
                result.fetchall.return_value = reminders
            elif "ui_finish" in statement:
                result.fetchone.return_value = (True,)
            else:
                raise AssertionError(statement)
            return result

        conn.execute.side_effect = execute
        sent = []

        def record(method, body):
            sent.append((method, body))
            return {"ok": True, "result": True if method == "answerCallbackQuery" else dict(
                message_id=body.get("message_id", 7), chat=dict(id=OWNER, type="private"),
                text=body["text"], **{"from": dict(id=BOT, is_bot=True)})}

        review = (Personal if personal else Review)(conn, "k" * 32, OWNER, BOT, record)
        query = {"id": "q", "from": {"id": OWNER, "is_bot": False}, "data": "confirm/" + "1" * 8 + "-1111-4111-8111-" + "1" * 12,
                 "message": {"message_id": 7, "chat": {"id": OWNER, "type": "private"}, "from": {"id": BOT, "is_bot": True}}}
        return review.callback(query), sent, calls

    def test_rows_drive_saved_and_elapsed_lines(self):
        from datetime import date, time as clock
        decision = ("active", "editMessageText", "t", "Walk", date(2027, 1, 2), clock(7))
        _, sent, _ = self.review(decision, [(0, "saved"), (60, "elapsed")])
        self.assertEqual(sent[0][1]["text"], "Confirmed · Walk\nSat, 2 Jan 2027, 7:00 AM (IST)\n"
                                             "Reminders: at start\nToo late for this date, not sent: 1 hour before")
        _, sent, _ = self.review(decision, [(0, "elapsed"), (60, "elapsed")])
        self.assertTrue(sent[0][1]["text"].endswith("\nReminders: none\nToo late for this date, not sent: 1 hour before, at start"))

    def test_recurring_rules_and_rehearsal_schema_keep_existing_text(self):
        from datetime import date, time as clock
        decision = ("active", "editMessageText", "t", "Walk", date(2027, 1, 2), clock(7))
        _, sent, _ = self.review(decision, [])
        self.assertEqual(sent[0][1]["text"], "Confirmed · Walk\nSat, 2 Jan 2027, 7:00 AM (IST)")
        _, sent, calls = self.review(decision, [(0, "saved")], personal=False)
        self.assertEqual(sent[0][1]["text"], "Confirmed · Walk\nSat, 2 Jan 2027, 7:00 AM (IST)")
        self.assertFalse(any("ui_decision_reminders" in c for c in calls))

    def test_non_confirmation_outcomes_do_not_query_reminders(self):
        from datetime import date, time as clock
        for decision in (("expired", "editMessageText", "t", "Walk", date(2027, 1, 2), clock(7)),
                         ("active", "answerCallbackQuery", "t", "Walk", date(2027, 1, 2), clock(7))):
            _, sent, calls = self.review(decision, [])
            self.assertFalse(any("ui_decision_reminders" in c for c in calls))
            self.assertNotIn("Reminders", sent[0][1]["text"])


if __name__ == "__main__":
    unittest.main()
