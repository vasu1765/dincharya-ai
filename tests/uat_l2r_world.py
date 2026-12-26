"""LOGIC-ONLY fakes for the L2R acceptance harness. Nothing here is Level 2 evidence: the transport, the application, the
database and the process controller are all invented, deterministic stand-ins. Provenance of every run built on them is
`fake-transport` (states carry the FAKE- prefix) and no aggregate built on them can be PASS."""
import copy
from datetime import date, datetime, timedelta
from hashlib import sha256
import re
from uuid import uuid4

from tests import test_uat_isolated_telegram_e2e as base
from tools.uat.isolated import lunar_fixture
from tools.uat.isolated.telegram import e2e, userclient

IST, ROOT = base.IST, base.ROOT
START_WALL = datetime(2026, 12, 10, 12, 0, tzinfo=IST).timestamp()
DATABASE = "9977766"
WORKER = {"pid": 4242, "start_ticks": 777}
CLUSTER = {"system_id": DATABASE, "postmaster_pid": 11, "postmaster_start_ticks": 5}


class HarnessClock(base.Clock):
    def __init__(self):
        super().__init__()
        self.wall = START_WALL


def harness_manifest():
    """The approved manifest, unmodified. Manifest v5 renamed the monthly rule `rent {tag}` so it no longer
    contains the modify/cancel case's match fragment `review {tag}` (previously an ambiguous, fail-closed match)."""
    manifest, _ = e2e.load_manifest(ROOT)
    return copy.deepcopy(manifest)


class ManifestWorld(base.FakeWorld):
    """A fake Telegram account plus fake application and database covering every behaviour the 24-case manifest drives."""

    def __init__(self, clock, **kw):
        super().__init__(clock, **kw)
        self.lunar_first = lunar_fixture.expected_inputs(ROOT)["expected_first_dates"]["lunar-first"]
        self.pending_lunar = self.modify_target = None
        self.lunar_ids, self.expiring, self.offers_made = set(), {}, 0
        self.barrier_rule = self.barrier_identity = None
        self.barrier_delivers = True
        self.barrier_hold_wall = None
        self.dead_worker = False
        self.unrecorded = None

    # -- request parsing --------------------------------------------------------------------------------------------
    def parse(self, text):
        title = re.match(r"Schedule (.+?) (?:every|on|tomorrow)", text).group(1)
        clock_m = re.search(r"\bat ([0-9]{1,2})(?::([0-9]{2}))?\s*(AM|PM)?(?![a-z])", text)
        if clock_m is None:
            return None
        hour, minute = int(clock_m.group(1)), int(clock_m.group(2) or 0)
        if clock_m.group(3):
            hour = hour % 12 + (12 if clock_m.group(3) == "PM" else 0)
        now = datetime.fromtimestamp(self.clock.wall, IST)
        offsets = [0 if m.group(0) == "at start" else int(m.group(1))
                   for m in re.finditer(r"(\d+) minutes before|at start", text)]
        at = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
        lunar = "every Shukla" in text
        freq, starts = "once", None
        if lunar:
            freq, starts = "lunar", date.fromisoformat(self.lunar_first)
        elif "every day" in text:
            freq, starts = "daily", (at.date() if at > now else at.date() + timedelta(days=1))
        elif re.search(r"every (Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday)", text):
            freq = "weekly"
            day = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"].index(
                re.search(r"every ([A-Z][a-z]+day)", text).group(1))
            starts = next((at + timedelta(days=n)).date() for n in range(1, 9)
                          if (at + timedelta(days=n)).weekday() == day and (at + timedelta(days=n)) > now)
        elif "every year on" in text:
            month, day = map(int, re.search(r"every year on (\d\d)-(\d\d)", text).groups())
            starts = next((at + timedelta(days=n)).date() for n in range(0, 800)
                          if (at + timedelta(days=n)).month == month and (at + timedelta(days=n)).day == day
                          and at + timedelta(days=n) > now)
            freq = "yearly"
        elif "of every month" in text:
            day = int(re.search(r"the (\d+)(?:st|nd|rd|th)", text).group(1))
            starts = next((at + timedelta(days=n)).date() for n in range(0, 80)
                          if (at + timedelta(days=n)).day == day and at + timedelta(days=n) > now)
            freq = "monthly"
        elif re.search(r"on (\d{4}-\d{2}-\d{2})", text):
            starts = date.fromisoformat(re.search(r"on (\d{4}-\d{2}-\d{2})", text).group(1))
        elif "tomorrow" in text:
            starts = (now + timedelta(days=1)).date()
        return {"title": title, "hour": hour, "minute": minute, "frequency": freq, "starts": starts, "offsets": offsets,
                "lunar": lunar, "duration": "for 30 minutes" in text}

    # -- bot behaviour ----------------------------------------------------------------------------------------------
    def _expire(self):
        for p in self.db["proposal"]:
            if p["state"] == "pending" and self.clock.wall - self.expiring.get(p["id"], self.clock.wall) > 900:
                p["state"] = "expired"

    def _handle_text(self, text, update):
        if text == "/help":
            self._ui(reply_update=update, message=self._bot("Schedule in IST. Send one request."))
        elif text in ("/rules", "/paused"):
            paused = text == "/paused"
            rules = [p for p in self.db["proposal"] if p["state"] == ("paused" if paused else "active")
                     and p["id"] not in {c["proposal"] for c in self.db["ui_change"] if c["action"] != "replace"}]
            if not rules:
                self._ui(reply_update=update, message=self._bot("No paused rules." if paused else "You have no active schedules."))
            else:
                lines, buttons = (["Paused schedules"] if paused else ["Your schedules · page 1 of 1 (IST)"]), []
                for n, p in enumerate(rules, 1):
                    lines.append(f"{n}. {p['title']} · {p['frequency'].title()} at {p['at_time'][:5]} · Duration unspecified")
                    for action in (("resume",) if paused else ("modify", "cancel", "pause")):
                        token = f"rule/{uuid4()}"
                        self.tokens[token] = (action, p["id"])
                        buttons.append((f"Resume {p['title']}" if paused else f"{action.title()} {n}", token))
                self._ui(reply_update=update, message=self._bot("\n".join(lines), buttons))
        elif text.startswith("What was the tithi"):
            self._ui(reply_update=update, message=self._bot(
                "Wed, 6 Dec 2023 · New Delhi (IST)\nSunrise: 7:00 AM · Sunset: 5:24 PM\nTithi at sunrise: Krishna Navami"))
        elif text == "automatic future occurrences":
            req = self.pending_lunar
            if "Moon" in req["title"]:
                self._ui(reply_update=update, message=self._bot("I have no checked dates for that lunar schedule, so nothing was saved."))
            else:
                self._preview(req, update)
        elif text.startswith("Replace with "):
            req = self.parse(text[len("Replace with "):])
            self._preview(req, update, replace=self.modify_target)
        elif text.startswith("Schedule"):
            req = self.parse(text)
            if req is None:
                self._ui(reply_update=update, message=self._bot("What time should it start?"))
            elif req["lunar"]:
                self.pending_lunar = req
                self._ui(reply_update=update, message=self._bot(f"Should I schedule only the first date ({self.lunar_first}), or later dates automatically too?"))
            else:
                self._preview(req, update)
        self.cursor = update + 1

    def _new_proposal(self, req, update, pid=None):
        pid = pid or str(uuid4())
        self.db["proposal"].append({"id": pid, "request_id": update, "title": req["title"], "state": "pending",
                                    "frequency": req["frequency"], "starts": req["starts"].isoformat(),
                                    "at_time": f"{req['hour']:02d}:{req['minute']:02d}:00", "offsets": req["offsets"],
                                    "revision": 1})
        self.expiring[pid] = self.clock.wall
        if req["lunar"]:
            self.lunar_ids.add(pid)
        return pid

    def _preview(self, req, update, replace=None):
        pid = self._new_proposal(req, update)
        if replace:
            self.db["ui_change"].append({"proposal": pid, "target": replace, "action": "replace", "outcome": None})
        when = datetime.combine(req["starts"], datetime.min.time()).replace(hour=req["hour"], minute=req["minute"])
        conflicting = [p for p in self.db["proposal"] if req["duration"] and p["state"] == "active"
                       and p["id"] != pid and abs(int(p["at_time"][:2]) * 60 + int(p["at_time"][3:5])
                                                  - (req["hour"] * 60 + req["minute"])) < 30]
        if conflicting:
            self.offers_made += 1
            oid = self.offers_made
            mid = self._bot(f"Conflicts: Page 1 of 1 (1 total)\n\n{req['title']} on {when:%Y-%m-%d} at {when:%H:%M} IST "
                            f"overlaps {conflicting[0]['title']}.",
                            (("Details", f"inspect|{oid}|1"), ("Don’t save", f"cancel|{oid}|1"),
                             ("Save anyway", f"approve|{oid}|1")))
            self._ui(proposal=pid, message=mid)
            self.db["offer"].append({"id": oid, "proposal": pid, "preview_call": self.db["ui_call"][-1]["id"],
                                     "state": "offered", "digest": sha256(f"offer-{oid}".encode()).hexdigest(),
                                     "revision": 1, "operation": None})
            self.db["offer_delivery"].append({"offer": oid, "state": {"page_message_ids": [mid]}})
            self.preview_msg[pid] = mid
            return
        mid = self._bot(f"Preview · {req['title']}\n{when:%Y-%m-%d} at {when:%H:%M} IST\nConfirm to save.",
                        (("Confirm", f"confirm/{pid}"), ("Cancel", f"cancel/{pid}")))
        self.preview_msg[pid] = mid
        self._ui(proposal=pid, message=mid)

    def _marker(self, pid, verb, outcome, *, offer=None):
        proposal = self._proposal(pid)
        call = next(c for c in self.db["ui_call"] if c["proposal"] == pid and c["method"] == "sendMessage")
        op = str(uuid4())
        if offer is None:
            receipt = f"preview-v1:{call['id']}:{call['chat']}:{call['message']}"
            revision = str(proposal["revision"])
        else:
            receipt = f"override-v2:{call['id']}:{call['chat']}:{call['message']}:{offer['id']}:{offer['digest']}"
            revision, offer["operation"] = str(offer["revision"]), op
        self.db["journal_operation"].append({
            "operation": op, "outcome": outcome, "event": "approval_consumption", "subject": pid,
            "decision": "accept" if verb == "confirm" else "reject", "request": str(proposal["request_id"]),
            "revision": revision, "receipt_sha256": sha256(receipt.encode()).hexdigest(),
            "intent_sha256": sha256(op.encode()).hexdigest()})

    def _activate(self, p):
        self.seq["occurrence"] += 1
        starts = datetime.fromisoformat(f"{p['starts']}T{p['at_time']}").replace(tzinfo=IST)
        self.db["occurrence"].append({"id": self.seq["occurrence"], "rule": p["id"], "starts": starts.isoformat(),
                                      "enabled": True})
        for minutes in p["offsets"]:
            self.seq["slot"] += 1
            self.db["slot"].append({"id": self.seq["slot"], "occurrence": self.seq["occurrence"], "minutes": minutes,
                                    "due": starts.timestamp() - 60 * minutes, "state": "pending", "attempts": 0,
                                    "chat": None, "message": None})

    def _set_enabled(self, rule, enabled):
        for o in self.db["occurrence"]:
            if o["rule"] == rule:
                o["enabled"] = enabled

    def _edit(self, message_id, pid, label, title, text=None):
        self.rows[message_id] = userclient.Row(self.rows[message_id].id, False, self.rows[message_id].sender_id,
                                               self.rows[message_id].chat_id, self.rows[message_id].date,
                                               text or f"{label} · {title}\n", (), self.clock.wall)
        text = self.rows[message_id].text
        self.sent_facts.append({"message_id": message_id + self.id_offset, "chat_id": base.USER, "date": self.clock.wall,
                                "text_sha256": e2e.sha256(text.encode()), "method": "editMessageText"})
        self._ui(proposal=pid, method="editMessageText", message=message_id + self.id_offset)

    def click(self, message_id, data, timeout):
        self.clicks.append((message_id, data))
        row = self.rows[message_id]
        allowed = row.buttons if self.refuse_removed else self.origin[message_id]
        if data not in [d for _, d in allowed] and self.platform_refuse:
            raise userclient.PlatformRefused("DATA_INVALID")
        self._expire()
        update = self.next_update
        self.next_update += 1
        self.cursor = update + 1
        self.update_facts.append({"update_id": update, "kind": "callback", "from_id": base.USER, "chat_id": base.USER,
                                  "message_id": message_id, "text": "", "date": self.clock.wall, "data": data})
        if "|" in data:
            verb, oid, _ = data.split("|")
            offer = next(o for o in self.db["offer"] if str(o["id"]) == oid)
            if verb == "approve" and offer["state"] == "offered":
                p = self._proposal(offer["proposal"])
                p["state"] = "active"
                offer["state"] = "consumed"
                self._marker(p["id"], "confirm", "active", offer=offer)
                self._activate(p)
                self._edit(message_id, p["id"], "Confirmed", p["title"], text="Saved at the same time as the overlapping dates you reviewed.")
            return None
        if data.startswith("rule/"):
            action, target = self.tokens[data]
            source = self._proposal(target)
            if action == "modify":
                self.modify_target = target

                def prompt():
                    self._ui(reply_update=update, message=self._bot(
                        "Send the new version in full, starting with Replace with. For example: Replace with Schedule ..."))
                self.queue.append((self.clock.wall + 0.5, prompt))
                return None
            pid = str(uuid4())
            self.db["proposal"].append(source | {"id": pid, "request_id": update, "state": "pending"})
            self.expiring[pid] = self.clock.wall
            self.db["ui_change"].append({"proposal": pid, "target": target, "action": action, "outcome": None})

            def preview():
                mid = self._bot(f"{action.title()} schedule · {source['title']}\n{source['starts']} at {source['at_time'][:5]} IST",
                                (("Confirm", f"confirm/{pid}"), ("Cancel", f"cancel/{pid}")))
                self.preview_msg[pid] = mid
                self._ui(proposal=pid, message=mid)
            self.queue.append((self.clock.wall + 0.5, preview))
            return None
        verb, pid = data.split("/")
        if self.preview_msg.get(pid) != message_id + self.id_offset:
            return "This control does not belong to this message."
        p = self._proposal(pid)
        if p["state"] == "expired":
            self._edit(message_id, pid, "Preview expired", p["title"])
            return None
        if p["state"] != "pending":
            if not any(c["proposal"] == pid and c["method"] == "answerCallbackQuery" for c in self.db["ui_call"]):
                self._ui(proposal=pid, method="answerCallbackQuery", chat=None, message=None)
            return {"active": "Already confirmed. To change it, open /rules.", "cancelled": "Already cancelled.",
                    "expired": "This preview expired. Request a fresh one."}[p["state"]]
        change = next((c for c in self.db["ui_change"] if c["proposal"] == pid), None)
        if verb == "cancel" or change is None:
            p["state"] = "active" if verb == "confirm" else "cancelled"
            label, outcome = ("Confirmed" if verb == "confirm" else "Cancelled"), p["state"]
            if p["state"] == "active":
                self._activate(p)
        else:
            target = self._proposal(change["target"])
            action = change["action"]
            outcome = change["outcome"] = {"cancel": "removed", "pause": "paused", "resume": "resumed",
                                           "replace": "replaced"}[action]
            if action == "replace":
                p["state"], label = "active", "Replacement confirmed"
                target["state"] = "cancelled"
                self._set_enabled(target["id"], False)
                self._activate(p)
            elif action == "cancel":
                p["state"], label, target["state"] = "cancelled", "Future schedule cancelled", "cancelled"
                self._set_enabled(target["id"], False)
            elif action == "pause":
                p["state"], label, target["state"] = "cancelled", "Paused", "paused"
                self._set_enabled(target["id"], False)
            else:
                p["state"], label, target["state"] = "active", "Confirmed", "active"
                self._set_enabled(target["id"], True)
        self._marker(pid, verb, outcome)
        self._edit(message_id, pid, label, p["title"])
        return None

    def snapshot(self):
        self._deliver()
        self._expire()
        snap = copy.deepcopy(self.db) | {"cursor": self.cursor}
        snap["lunar_rule"] = [{"rule": p["id"], "state": p["state"]} for p in self.db["proposal"] if p["id"] in self.lunar_ids]
        return snap

    # -- worker: reserve at the attempt, settle at the delivery -----------------------------------------------------
    def _worker(self):
        if self.worker_off or self.dead_worker:
            return
        occurrences = {o["id"]: o for o in self.db["occurrence"]}
        for slot in self.db["slot"]:
            occ = occurrences[slot["occurrence"]]
            if slot["state"] == "sending":
                rule = self._proposal(occ["rule"])
                if self.barrier_rule == occ["rule"]:
                    self._hold(slot, occ, rule)
                    continue
                due = datetime.fromtimestamp(slot["due"], IST)
                mid = self._bot(f"{rule['title']} · {due:%d %b %Y, %I:%M %p} IST")
                slot.update(state="sent", chat=base.USER, message=mid)
                attempt = next(a for a in self.db["attempt"] if a["slot_id"] == slot["id"] and a["outcome"] == "pending")
                attempt.update(outcome="sent", chat=base.USER, message=mid)
                reservation = next(r for r in self.db["delivery_reservation"] if r["lease"] == attempt["token"])
                self.db["delivery_outcome"].append({"operation": reservation["operation"], "outcome": "sent",
                                                    "chat": base.USER, "message": mid,
                                                    "receipt_sha256": sha256(str(mid).encode()).hexdigest()})
            elif slot["state"] == "pending" and slot["due"] <= self.clock.wall:
                slot["attempts"] += 1
                token, op = str(uuid4()), str(uuid4())
                self.db["attempt"].append({"token": token, "slot_id": slot["id"], "outcome": "pending", "chat": None,
                                           "message": None})
                self.db["delivery_reservation"].append({"operation": op, "rule": occ["rule"], "starts": occ["starts"],
                                                        "minutes": slot["minutes"], "attempt": slot["attempts"],
                                                        "lease": token, "intent_sha256": sha256(op.encode()).hexdigest()})
                slot["state"] = "uncertain" if self.delivery_down else "sending"

    def _hold(self, slot, occ, rule):
        """The external transport wrapper's view: the request went out, Telegram answered, the response is withheld."""
        if self.barrier_identity is None:
            reservation = next(r for r in self.db["delivery_reservation"] if r["rule"] == occ["rule"]
                               and r["attempt"] == slot["attempts"])
            self.barrier_identity = {"operation": reservation["operation"], "attempt": slot["attempts"],
                                     "lease_token": reservation["lease"], "wall": self.clock.wall}
            if self.barrier_delivers:    # the message reached the user but the app never recorded it: the unknown outcome
                due = datetime.fromtimestamp(slot["due"], IST)
                row = self._new(out=False, sender_id=self.bot_id, text=f"{rule['title']} · {due:%d %b %Y, %I:%M %p} IST")
                self.unrecorded = row.id

    def recover_unknown(self):
        self.dead_worker = False
        self.killed = False
        for slot in self.db["slot"]:
            if slot["state"] == "sending":
                slot["state"] = "uncertain"
        self.barrier_rule = None

    def facts(self):
        facts = super().facts()
        return facts


# --- fake guest-side collaborators of vm.fault_controller (the process controller and the transport witness) -----------
class WorldWitness:
    """TransportWitness over the fake world: events appear exactly when the fake worker holds the response."""

    def __init__(self, world):
        self.world, self.log, self.seq, self.observed = world, [], 0, False

    def arm(self, rule):
        self.world.barrier_rule = rule

    def _add(self, kind, pid, start_ticks, wall):
        ident = self.world.barrier_identity
        self.seq += 1
        event = {"seq": self.seq, "kind": kind, "operation": ident["operation"], "attempt": ident["attempt"],
                 "lease_token": ident["lease_token"], "pid": pid, "start_ticks": start_ticks, "wall": wall}
        self.log.append(event)
        return event

    def events(self):
        if self.world.barrier_identity is not None and not self.observed:
            self.observed = True
            for kind in ("send-begin", "transport-ack", "barrier-held"):
                self._add(kind, 0, 0, self.world.clock.wall)
        return [dict(e) for e in self.log]

    def record(self, kind, *, pid, start_ticks, wall):
        return self._add(kind, pid, start_ticks, wall)

    def sent_fact(self):
        row = getattr(self.world, "unrecorded", None) and self.world.rows.get(self.world.unrecorded)
        if not row or not self.observed:
            return None
        return {"message_id": row.id, "chat_id": base.USER, "date": row.date,
                "text_sha256": sha256(row.text.encode()).hexdigest(), "method": "sendMessage"}

    def release(self):
        self.world.barrier_rule = None


class WorldProcess:
    def __init__(self, world):
        self.world = world

    def current(self):
        if self.world.dead_worker:           # TC03-A2 T-07b: a killed worker is no longer a current instance
            raise l2r_protocol.GuestOutcome("refused")
        return dict(WORKER)

    def kill(self, pid, start_ticks):
        assert (pid, start_ticks) == (WORKER["pid"], WORKER["start_ticks"])
        self.world.killed = self.world.dead_worker = True
        return {"gone": True, "wall": self.world.clock.wall}


class WorldCluster:
    def __init__(self):
        self.value = dict(CLUSTER)

    def identity(self):
        return dict(self.value)


class WorldReservations:
    def __init__(self, world):
        self.world = world

    def reservation(self, rule):
        snap = self.world.snapshot()
        slots = [s for s in snap["slot"] if any(o["rule"] == rule and o["id"] == s["occurrence"] for o in snap["occurrence"])]
        if len(slots) != 1 or slots[0]["attempts"] < 1:
            return None
        from tools.uat.isolated.telegram import receipts
        reserved = [r for r in snap["delivery_reservation"] if r["rule"] == rule and r["attempt"] == slots[0]["attempts"]]
        if len(reserved) != 1:
            return None
        return {"database": DATABASE, "slot": slots[0]["id"], "attempt": slots[0]["attempts"],
                "operation": reserved[0]["operation"], "lease_token": reserved[0]["lease"],
                "lease": receipts.lease_of(snap, rule)}


class WorldFencer:
    def __init__(self, world):
        self.world = world

    def quarantine(self, handoff):
        self.world.recover_unknown()
        return {"quarantined": True, "worker_fenced": True}


class HostControl:
    """The host's QEMU/systemd controls for the pause and egress faults, over the fake world."""

    def __init__(self, world):
        self.world = world

    def pause(self, deadline):
        self.world.paused = True
        return True

    def resume(self, deadline):
        self.world.paused = False
        self.world.queue = [(self.world.clock.wall, fn) for _, fn in self.world.queue]
        return True

    def disconnect(self, deadline):
        self.world.delivery_down = True
        return True

    def reconnect(self, deadline):
        self.world.delivery_down = False
        return True


# --- the end-to-end offline harness: framed guest channel, real validators, shared executor, vmhost.drive -------------
from unittest.mock import Mock  # noqa: E402

from tests import test_uat_l2r_vm as vmt  # noqa: E402
from tools.uat.isolated.telegram import agent_client, l2r_protocol, vmhost  # noqa: E402
from tools.uat.isolated.vm import admission as vm_admission, app_agent, channel, fault, fault_controller  # noqa: E402
from tools.uat.isolated.vm import canonical  # noqa: E402

NONCES = {"main": "a" * 32, "fault-presend": "b" * 32, "fault-unknown": "c" * 32}


def admit(run, manifest, nonce=None):
    g = vmt.grant(run)
    g["binding"]["identities"] = {"bot_id": base.PINS.bot_id, "test_user_id": base.PINS.user_id}
    g["binding"]["manifest_sha256"] = sha256(canonical(manifest)).hexdigest()
    raw = canonical(g)
    return vm_admission.Admission(sha256(raw).hexdigest(), nonce or NONCES[run], raw, 10,
                                  10 + vm_admission.RUN_SECONDS[run], "9" * 32)


class Harness:
    """Drives one run profile through `vmhost.drive` over a real framed channel into the real client and app handlers.
    LOGIC ONLY: the world, process controller and witness are fakes, so the summary carries fake-transport provenance."""

    def __init__(self, test, run, *, manifest=None, world_cls=ManifestWorld, process_cls=WorldProcess,
                 cluster_cls=WorldCluster, witness_cls=WorldWitness, native=False, database_id=DATABASE, tamper=None):
        self.run, self.manifest = run, manifest or harness_manifest()
        self.clock = HarnessClock()
        self.world = world_cls(self.clock)
        self.world.platform_refuse = False
        self.clocks = fault.Clocks(lambda: self.clock.mono,
                                   sample=lambda: fault.HostSample(self.clock.wall, self.clock.mono, self.clock.mono))
        self.witness, self.cluster = witness_cls(self.world), cluster_cls()
        self.controller = fault_controller.WorkerFaultController(
            self.witness, process_cls(self.world), self.cluster, WorldReservations(self.world), WorldFencer(self.world),
            mono=lambda: self.clock.mono, wall=lambda: self.clock.wall)
        world, controller = self.world, self.controller

        class Reader:
            def read(self, statement, deadline):
                return world.snapshot()

            def status(self, deadline):
                state = "killed" if world.dead_worker else "paused" if world.paused else "running"
                return {"app": state, "worker": "killed" if world.dead_worker else "running", "cursor": world.cursor,
                        **world.facts()}

        handlers = {
            "app": app_agent.AppAgent(reader=fault_controller.HandoffStatusReader(Reader(), self.controller),
                                      worker=TamperedWorker(self.controller, tamper) if tamper else self.controller, wall=lambda: self.clock.wall,
                                      monotonic=self.clocks.monotonic),
            "client": agent_client.ClientAgent(self.world, bot_username=base.PINS.bot_username,
                                               wall=lambda: self.clock.wall, monotonic=self.clocks.monotonic)}
        nonce = NONCES[run]
        dispatchers = {r: channel.GuestDispatcher(channel.Frames(channel.role_key(vmt.CHANNEL_KEY, nonce, r), nonce, r), h)
                       for r, h in handlers.items()}

        class Loopback(vmt.FakeStream):
            def __init__(self, role):
                super().__init__(b"")
                self.role = role

            def sendall(self, frame):
                self.reply.extend(dispatchers[self.role].exchange(frame))

        self.guest = channel.GuestPort(nonce=nonce, key=vmt.CHANNEL_KEY, dial=lambda n, r, t: Loopback(r),
                                       validator=l2r_protocol.ChannelValidator(), deadline=self.clock.mono + 60000,
                                       monotonic=self.clocks.monotonic)
        self.admission = admit(run, self.manifest, nonce)
        self.control = HostControl(self.world)
        ops = vmhost.NativeOps() if native else Mock()
        if native:
            ops.application_stack = lambda *a: base.FakeStack()
            ops.deny_pins = lambda a: base.DENY
            ops.stop_path = lambda a: base.tmpdir(test) / "STOP"
            ops.sleep = self.clock.sleep
            ops.host_fault_control = lambda a: self.control
            ops.verified_source = lambda a: ROOT
            ops.database_id = lambda a: database_id
        else:
            ops.application_stack.return_value = base.FakeStack()
            ops.deny_pins.return_value = base.DENY
            ops.stop_path.return_value = base.tmpdir(test) / "STOP"
            ops.sleep = self.clock.sleep
            ops.host_fault_control.return_value = self.control
            ops.verified_source.return_value = ROOT
            ops.database_id.return_value = database_id
        self.ops, self.ports = ops, None
        self.captured = []

    def drive(self):
        from unittest.mock import patch
        real = vmhost.VmPorts

        def capture(*a, **k):
            ports = real(*a, **k)
            self.ports = ports
            return ports
        with patch.object(vmhost, "VmPorts", capture):
            self.summary = vmhost.drive(self.ops, self.guest, self.admission, self.manifest, self.clocks,
                                        self.clock.mono + 50000)
        return self.summary


# --- evidence assembly for the aggregate (logic only) ----------------------------------------------------------------------
from hashlib import sha256 as _sha256  # noqa: E402

from tools.uat.isolated.telegram import l2r_acceptance  # noqa: E402
from tools.uat.isolated.vm import cleanup as vm_cleanup, digest  # noqa: E402
from tools.uat.isolated.vm.admission import invocation_map  # noqa: E402


class TamperedWorker:
    """Stands between the app agent and the controller to model a guest that reports a result the host must refuse."""

    def __init__(self, controller, tamper):
        self.controller, self.tamper = controller, tamper

    def handle(self, command, args, end):
        return self.tamper(command, self.controller.handle(command, args, end))


def cleanup_record(item):
    opening = {"version": 1, "selector": item.selector, "nonce": item.nonce, "owner_invocation": item.owner_invocation}
    units = invocation_map(vmt.invocations(item), item.nonce)
    readback = {role: {"unit": units[role][0], "invocation": units[role][1], "state": "inactive",
                       "restart_disabled": True, "pending_job": False, "populated": False, "recursive_members": [],
                       "media_handles": []} for role in ("app", "client")}
    profile = {"version": 1, "profile": "harness", "nonce": item.nonce, "status": "clean", "recovery_closed": True,
               "reasons": [], "roles": {role: {"unit_stopped": True, "qemu_exited": True, "connector_gone": True,
                                               "credential_media": "zeroized-removed", "scratch": "removed"}
                                        for role in ("app", "client")}}
    return {"opening": opening, "units": {k: list(v) for k, v in units.items()},
            "closed": vm_cleanup._closing(opening, units), "readback": readback, "profile": profile}


def profile_evidence(h):
    tip = _sha256(f"journal-tip-{h.run}".encode()).hexdigest()
    return l2r_acceptance.collect_profile(
        h.run, h.ports, h.summary, cleanup=cleanup_record(h.admission),
        journal={"status": "trusted_tip_match", "tip_sha256": tip, "records": 3}, trusted_tip=tip,
        database_id=DATABASE)


def as_live(evidence):
    """TEST-ONLY relabelling: what a genuine live run's summary would carry. It exists solely to exercise the aggregate's
    positive path and its mutations; the unrelabelled harness output is the logic-only evidence."""
    out = copy.deepcopy(evidence)
    out.summary["provenance"] = "live"
    for r in out.summary["results"]:
        r["state"] = r["state"].removeprefix("FAKE-")
        r["provenance"] = "live"
    return out


def binding_for(manifest, evidences):
    return {"candidate": "b" * 40, "manifest_sha256": sha256(canonical(manifest)).hexdigest(),
            "approval_digests": {e.run: e.summary["binding"]["approval_digest"] for e in evidences}}
