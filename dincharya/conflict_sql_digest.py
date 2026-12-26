"""Canonical digest primitives shared with the experimental Stage 1 SQL contract."""

from datetime import datetime, timedelta, timezone
from hashlib import sha256

EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)
MICROSECOND = timedelta(microseconds=1)


def _sha(text):
    return sha256(text.encode("utf-8")).hexdigest()


def _optional(value, absent):
    return absent if value is None else str(value)


def _utc_micros(value):
    if value is None:
        return "~"
    if value.utcoffset() is None:
        raise ValueError("canonical timestamps must have a UTC offset")
    return str((value - EPOCH) // MICROSECOND)


def _minutes(value):
    return "~" if value is None else ",".join(map(str, value))


def pair_text(ordinal, proposal, starts, ends, duration, offsets, partner_occurrence, partner_generation,
              partner_rule, partner_revision, partner_title, partner_starts, partner_ends, partner_duration,
              partner_offsets):
    """Match e0034_restore.pair_canon, hashing the full title as UTF-8."""
    return "|".join((
        str(ordinal), str(proposal), _utc_micros(starts), _utc_micros(ends), _optional(duration, "~"),
        _minutes(offsets), str(partner_occurrence), str(partner_generation), str(partner_rule),
        str(partner_revision), _sha(partner_title), _utc_micros(partner_starts), _utc_micros(partner_ends),
        _optional(partner_duration, "~"), _minutes(partner_offsets),
    ))


def pair_set_digest(ordered_pairs):
    """Hash pair texts in the ordinal order supplied by the database."""
    return _sha(";".join(ordered_pairs))


def _utc_seconds(value):
    micros = int(_utc_micros(value))
    seconds, fraction = divmod(abs(micros), 1_000_000)
    return f"{'-' if micros < 0 else ''}{seconds}.{fraction:06}"


def plan_digest(rows):
    """Match beta.civil_plan_digest_of, including the candidate and slot ordering."""
    return _sha("\n".join(
        "|".join((str(ordinal), _utc_seconds(starts), "-" if ends is None else _utc_seconds(ends),
                  _minutes(offsets), ",".join(map(_utc_seconds, due)), _optional(conflict, "-"), _minutes(partners)))
        for ordinal, starts, ends, offsets, due, conflict, partners in sorted(rows, key=lambda row: row[0])
    ))


def request_digest(proposal, revision, epoch, frequency, title, local_day, local_time, duration, offsets,
                   preference_revision):
    """Match beta.override_request_digest for a civil proposal."""
    return _sha("|".join((
        "override-v2-request", str(proposal), str(revision), str(epoch), frequency, _sha(title),
        local_day.isoformat(), local_time.isoformat(timespec="seconds"), _optional(duration, "-"),
        _minutes(offsets), _optional(preference_revision, "-"),
    )))


def offer_digest(request, plan, pairs):
    return _sha(f"override-v2:{request}:{plan}:{pairs}")


def override_receipt(preview_call, chat, message, offer, digest):
    return _sha(f"override-v2:{preview_call}:{chat}:{message}:{offer}:{digest}")
