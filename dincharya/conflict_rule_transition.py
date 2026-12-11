"""Safe pause/resume bound to the CURRENT rule revision and enabling generation (experimental unified).

The owner reviews a preview; applying it recomputes the same snapshot under the database writer lock. A changed revision,
enabling generation or conflict set is a fresh-review refusal that writes nothing. Resume into a conflict is refused
(no override route for resume). Exact replay of a committed transition reads the stored result first.
"""
from dataclasses import dataclass
from uuid import UUID

from dincharya.journal_operations import _idle

ACTIONS = ("pause", "resume")


class TransitionRefused(Exception):
    def __init__(self, reason, *, fresh_review=False):
        super().__init__(reason)
        self.reason, self.fresh_review = reason, fresh_review


@dataclass(frozen=True)
class TransitionPreview:
    rule_id: str
    action: str
    revision: int
    generation_digest: str
    conflict_digest: str

    def __post_init__(self):
        if type(self.rule_id) is not str or str(UUID(self.rule_id)) != self.rule_id:
            raise ValueError("Invalid rule identity")
        if self.action not in ACTIONS or type(self.revision) is not int or self.revision <= 0:
            raise ValueError("Invalid transition preview")
        for digest in (self.generation_digest, self.conflict_digest):
            if type(digest) is not str or len(digest) != 64 or digest != digest.lower():
                raise ValueError("Invalid transition digest")


class RuleTransitionGateway:
    def __init__(self, gateway, owner, bot):
        if type(owner) is not int or type(bot) is not int or owner <= 0 or bot <= 0:
            raise ValueError("Owner and bot identity required")
        self.gateway, self.owner, self.bot = gateway, owner, bot

    def preview(self, rule_id, action):
        if action not in ACTIONS:
            raise TransitionRefused("unsupported_action")
        _idle(self.gateway)
        row = self.gateway.execute("SELECT * FROM beta.preview_rule_transition(%s,%s,%s,%s)",
                                   (self.owner, self.bot, rule_id, action)).fetchone()
        if row is None:
            raise TransitionRefused("unavailable")
        status, reason, revision, generation, conflicts = row[:5]
        if status != "ok":
            raise TransitionRefused(reason or status)
        return TransitionPreview(rule_id, action, revision, generation, conflicts)

    def apply(self, preview, request_id):
        """Return the resulting rule state. Replay comes first, read-only; nothing is written on a refusal."""
        if type(request_id) is not int or not 0 < request_id <= 2**63 - 1:
            raise ValueError("Invalid request identity")
        _idle(self.gateway)
        stored = self.gateway.execute("SELECT * FROM beta.rule_transition_replay(%s,%s,%s,%s,%s)",
                                      (self.owner, self.bot, preview.rule_id, preview.action, request_id)).fetchone()
        if stored is not None:
            return stored[0]
        row = self.gateway.execute(
            "SELECT * FROM beta.apply_rule_transition(%s,%s,%s,%s,%s,%s,%s,%s)",
            (self.owner, self.bot, preview.rule_id, preview.action, request_id, preview.revision,
             preview.generation_digest, preview.conflict_digest)).fetchone()
        status, reason, state = row[:3]
        if status == "applied":
            return state
        raise TransitionRefused(reason or status, fresh_review=status == "fresh_review")
