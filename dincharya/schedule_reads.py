"""The saved schedules as the calendar returns them, and their repeat in words. Shared by the live review and the API; whoever
inherits this supplies `conn`, `owner` and `bot`."""
from dincharya import telegram_ui as ui

RULE_PAGES = 17                 # the most pages the calendar serves
PAGE = 6


class ScheduleReads:
    def active_rules(self):
        """Every active schedule row, as beta.ui_rule_page_v2 returns them."""
        found = []
        for page in range(1, RULE_PAGES + 1):
            rows = self.conn.execute("SELECT * FROM beta.ui_rule_page_v2(%s,%s,%s)", (self.owner, self.bot, page)).fetchall()
            found += rows
            if not rows or len(found) >= rows[0][-1]:
                break
        return found

    def paused_rules(self):
        found = []
        for page in range(1, RULE_PAGES + 1):
            rows = self.conn.execute("SELECT * FROM beta.ui_paused_conflict_rules(%s,%s,%s)", (self.owner, self.bot, page)).fetchall()
            found += rows
            if len(rows) < PAGE:
                break
        return found

    def repeat_text(self, row):
        """How one listed schedule repeats, with its time."""
        rule, _, _, freq, day, clock, *_ = row
        if freq == "gregorian" and getattr(self, "gregorian_recurrence", False):
            return self.gregorian_summary(rule, clock)
        if freq == "once":
            return f"{ui.day(day)} at {ui.clock(clock)}"
        words = {"daily": "Every day", "weekly": f"Every {day:%A}", "yearly": f"Every year on {day.day} {day:%b}", "lunar once": "One lunar date",
                 "lunar monthly": "Every lunar month", "lunar annual": "Every lunar year"}.get(freq, freq.capitalize())
        return f"{words} at {ui.clock(clock)}"

    def gregorian_summary(self,rule,clock=None):
        found=self.gregorian_rule(rule)
        return found.summary(clock) if found is not None else ""

    def gregorian_rule(self,rule):
        from dincharya.gregorian import GregorianRecurrence

        spec,=self.conn.execute("SELECT beta.ui_gregorian_spec(%s,%s,%s)",(self.owner,self.bot,rule)).fetchone()
        return GregorianRecurrence.from_payload(spec) if spec is not None else None
