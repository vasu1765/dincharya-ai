"""GET /v1/reminders: what the phone rings by itself. Contract: docs/engineering/m12/NOTIFY.md section 3."""
from dincharya.api.views import at

MOST = 200


def reminders(source, now, phone):
    feed = source.value("beta.phone_feed", phone)
    rows = feed["reminders"]
    more = len(rows) > MOST
    return dict(
        channel=feed["channel"], this_phone=feed["mine"], armed_at=at(feed["armed_at"]), armed=feed["armed"], wait_seconds=feed["wait"],
        reminders=[dict(id=str(row["id"]), event_id=str(row["event"]), title=row["title"], starts=at(row["starts"]), due=at(row["due"]),
                        study=row["study"]) for row in rows[:MOST]],
        until=at(rows[MOST]["due"] if more else feed["until"]), more=more, settled=[str(key) for key in feed["settled"]])


VIEWS = {"reminders": reminders}


def add(api, answer):
    from uuid import UUID

    @api.get("/v1/reminders")
    def reminders_route(phone: UUID):
        return answer("reminders", phone)
