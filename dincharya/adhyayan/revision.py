"""Deterministic spaced revision (`leitner.v1`). Pure: the caller supplies the local date and the policy."""
from dataclasses import dataclass
from datetime import date, timedelta

ALGORITHM = "leitner.v1"
RESULTS = ("done", "partial", "skipped", "quiz_result")


@dataclass(frozen=True)
class RevisionPolicy:
    """The owner's settings. `intervals[n]` is the number of days after which box n+1 is due."""
    intervals: tuple = (1, 3, 7, 14, 30, 60)
    up_percent: int = 80
    reset_percent: int = 50

    def __post_init__(self):
        days = self.intervals
        if (type(days) is not tuple or not 1 <= len(days) <= 10 or any(type(n) is not int or not 1 <= n <= 3650 for n in days)
                or list(days) != sorted(set(days))):
            raise ValueError("Give 1 to 10 increasing intervals in days.")
        if any(type(n) is not int for n in (self.up_percent, self.reset_percent)) or not 0 <= self.reset_percent <= self.up_percent <= 100 \
                or self.up_percent == 0:
            raise ValueError("The pass mark must be at least the reset mark, between 1 and 100 percent.")

    @classmethod
    def from_settings(cls, learning):
        names = {"revision_intervals": "intervals", "up_percent": "up_percent", "reset_percent": "reset_percent"}
        return cls(**{field: learning[key] for key, field in names.items() if learning.get(key) is not None})


def move(result, score, out_of, policy):
    """1 = one box up, 0 = same box, -1 = back to box 1. A score decides when one was reported."""
    if result not in RESULTS:
        raise ValueError("Unknown result.")
    if (score is None) != (out_of is None) or (result == "quiz_result" and score is None):
        raise ValueError("Give both a score and its maximum.")
    if score is not None:
        if type(score) is not int or type(out_of) is not int or not 0 <= score <= out_of or out_of < 1:
            raise ValueError("The score must be between zero and its maximum.")
        if result in ("done", "quiz_result"):
            return 1 if 100 * score >= policy.up_percent * out_of else -1 if 100 * score < policy.reset_percent * out_of else 0
    return {"done": 1, "partial": 0, "skipped": -1}[result]


def next_item(box, result, today, policy, score=None, out_of=None):
    """(box, due) after one report. `box` is None before the first report, which always creates box 1."""
    if type(today) is not date:
        raise ValueError("A local calendar date is required.")
    step = move(result, score, out_of, policy)
    last = len(policy.intervals)
    new = 1 if box is None or step < 0 else min(min(box, last) + step, last)
    return new, today + timedelta(days=policy.intervals[new - 1])
