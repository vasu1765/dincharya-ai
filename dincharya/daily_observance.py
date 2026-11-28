"""Reviewed Delhi observance comparisons for read-only inquiries."""
from datetime import date
import re

# These dates are published observance results with distinct authorities.
# Neither the birth-tithi rule nor this lookup can materialize a reminder.
_JANMASHTAMI = {
    "2025": (
        (date(2025,8,15), "Smarta (Drik Panchang)"),
        (date(2025,8,16), "Vaishnava (ISKCON Delhi)"),
    ),
    "2026": (
        (date(2026,9,4), "Smarta and Vaishnava (IMD Rashtriya Panchang)"),
    ),
}


def observance_reply(text):
    match=re.fullmatch(r"/observance janmashtami ([0-9]{4})",text.casefold())
    if not match:
        return "Use /observance janmashtami 2025 or /observance janmashtami 2026."
    rows=_JANMASHTAMI.get(match[1])
    if not rows:
        return "Janmashtami dates need a reviewed Delhi observance source for that year."
    return "Janmashtami · reviewed observance dates\n"+"\n".join(
        f"{label}: {day:%d %B %Y}" for day,label in rows)
