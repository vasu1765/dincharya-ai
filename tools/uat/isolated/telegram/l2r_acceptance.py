"""Fail-closed L2R acceptance aggregate (pure host-side logic; no I/O, no network, no guest access).

One aggregate binds, for the three mandatory run profiles (`main`, `fault-presend`, `fault-unknown`): the exact approved
24-case manifest digest and candidate, each profile's own approval digest, every case result (digest), the processed-update
ledger, an independent SQL / authenticated-journal / Telegram receipt cross-check, the fault and recovery evidence and the
per-profile VM cleanup record (consumed from `vm.cleanup`). A missing, extra, refused, unverified or inconsistent element
makes the verdict NOT-PASSED. Nothing in this module trusts a boolean its producer supplied: the cross-check, fault and
cleanup records carry raw facts and are re-derived here.

LOGIC-ONLY. A mocked or fake-transport run (provenance other than `live`) can never be PASS. The only live provenance is
the one `vmhost.drive` grants to the reviewed native adapter. The offline foreign-actor case stays labelled offline.
"""

from dataclasses import dataclass, field

from . import correlate, e2e, l2r_protocol, receipts
from ..vm import ENVIRONMENT, Refused, digest, hex_value
from ..vm import fault_barrier
from ..vm.admission import invocation_map
from ..vm.cleanup import verify_stopped

SCHEMA = "dincharya-l2r-acceptance-v1"
PASS, NOT_PASSED = "PASS", "NOT-PASSED"
LIVE_CLASS, LOGIC_CLASS = "LEVEL2-LIVE-CANDIDATE", "LOGIC-ONLY-NOT-LEVEL2"
FAULT_RUN_KIND = {"main": "pause-application", "fault-presend": "disconnect-egress", "fault-unknown": "kill-application"}


@dataclass
class ProfileEvidence:
    run: str
    summary: dict                     # the shared executor's summary (`VmPorts.execute`)
    cleanup: dict                     # {"opening", "units", "closed", "readback"} from vm.cleanup (C1)
    crosscheck: dict                  # `cross_check(...)` output
    database_id: str = ""             # system identifier read by the separate read-only evidence identity
    fault: dict = field(default_factory=dict)   # `VmFaults.evidence()`


def collect_profile(run, ports, summary, *, cleanup, journal, trusted_tip, database_id, mapping=None):
    """Assemble one profile's evidence from the live (or logic-only) VM ports after the run, before teardown. Reads only
    what the ports already expose: the read-only snapshot, the bot-side facts, the client's own ledger and the fault trail."""
    snapshot = receipts.parse_snapshot(ports.snapshot())
    observed = [(i, correlate.text_sha256(versions[-1][0])) for i, versions in sorted(ports.user.ledger.versions.items())]
    crosscheck = cross_check(snapshot, ports.status(), observed, journal, system_id=database_id,
                             trusted_tip=trusted_tip, mapping=mapping)
    fault = ports.faults.evidence() if ports.faults is not None else {}
    return ProfileEvidence(run, summary, cleanup, crosscheck, database_id, fault)


# --- independent SQL / journal / Telegram receipt cross-check ----------------------------------------------------------
def cross_check(snapshot, status, observed, journal, *, system_id, trusted_tip, mapping=None):
    """Bind the SQL receipts, the bot-side sends, the processed-update ledger and the CLIENT-side observation.

    snapshot : parsed `receipts` snapshot read by the separate read-only evidence identity.
    status   : the app guest's bot-side facts (`updates`, `sent`).
    observed : the client guest's final rows of the bot chat, as `[(message_id, text_sha256), ...]` (one entry per row seen).
    journal  : `{"status", "tip_sha256", "records"}` from `app_evidence` (authenticated journal check).
    trusted_tip : the independently supplied journal tip digest (custody), never read from the app guest.
    mapping  : bot-side id -> client-observed id where the id domains differ (proven by the correlator); None = identical.
    """
    mapping = mapping or {}
    digests = {}
    for fact in status["sent"]:
        digests[fact["message_id"]] = fact["text_sha256"]            # the LAST send or edit names the final text
    sql_ids = {r["message"] for r in snapshot["ui_call"] if r["method"] == "sendMessage" and r["state"] == "received"
               and r["message"] is not None}
    delivered = [r for r in snapshot["delivery_outcome"] if r["outcome"] == "sent"]
    sql_ids |= {r["message"] for r in delivered}
    return {"system_id": system_id, "snapshot_sha256": digest(snapshot),
            "journal": {"status": journal["status"], "tip_sha256": journal["tip_sha256"],
                        "trusted_tip_sha256": trusted_tip, "records": journal["records"]},
            "sql_ids": sorted(sql_ids), "sent_ids": sorted({f["message_id"] for f in status["sent"]
                                                            if f["method"] == "sendMessage"}),
            "final_digests": {str(k): v for k, v in sorted(digests.items())},
            "delivered_ids": sorted(r["message"] for r in delivered),
            "mapping": {str(k): v for k, v in sorted(mapping.items())},
            "observed": [[i, d] for i, d in observed],
            "update_ids": sorted(u["update_id"] for u in status["updates"])}


def unrecorded_allowance(summary):
    """The unknown outcome may leave ONE delivered message the killed application never recorded (zero or one, counted
    by the executor from the client side). The cross-check must account for exactly that many, never more."""
    counts = [r.get("fault", {}).get("observed_deliveries") for r in summary.get("results", [])
              if isinstance(r.get("fault"), dict) and r["fault"].get("kind") == "kill-application"]
    return counts[0] if len(counts) == 1 and counts[0] in (0, 1) else 0


def verify_cross_check(rec, summary, expected_system_id):
    """Every disagreement between SQL, journal, bot-side facts and the client's own observation (empty = agree)."""
    why = []
    try:
        if rec["system_id"] != expected_system_id:
            why.append("SQL evidence names another database cluster")
        journal = rec["journal"]
        if (journal["status"] != "trusted_tip_match" or not hex_value(journal["tip_sha256"], 64)
                or journal["tip_sha256"] != journal["trusted_tip_sha256"]):
            why.append("journal is not bound to the independently supplied trusted tip")
        sql, sent = set(rec["sql_ids"]), set(rec["sent_ids"])
        unrecorded = sent - sql
        if (sql - sent or len(sql) != len(rec["sql_ids"]) or len(sent) != len(rec["sent_ids"])
                or len(unrecorded) != unrecorded_allowance(summary)):
            why.append("SQL receipts and bot-side sends disagree")
        sql |= unrecorded
        mapping = {int(k): v for k, v in rec["mapping"].items()}
        seen = [row[0] for row in rec["observed"]]
        if len(set(seen)) != len(seen):
            why.append("the client observed one bot message twice (duplicate user-visible delivery)")
        client = {row[0]: row[1] for row in rec["observed"]}
        for bot_id in sorted(sql):
            mapped = mapping.get(bot_id, bot_id)
            if mapped not in client:
                why.append("a receipted bot message was never observed by the client")
            elif client[mapped] != rec["final_digests"].get(str(bot_id)):
                why.append("client-observed text differs from the bot-side content digest")
        if set(seen) - {mapping.get(i, i) for i in sql}:
            why.append("the client observed a bot message no receipt explains")
        by_text = {}
        for bot_id in rec["delivered_ids"]:
            by_text.setdefault(rec["final_digests"].get(str(bot_id)), []).append(bot_id)
        if any(len(ids) > 1 for ids in by_text.values()):
            why.append("one reminder text was delivered more than once")
        if rec["update_ids"] != summary["updates"]:
            why.append("bot-side processed updates differ from the executor's update ledger")
    except (KeyError, TypeError, ValueError):
        why.append("cross-check record is malformed")
    return why


# --- fault and recovery evidence ----------------------------------------------------------------------------------------
def verify_fault(run, rec, approval_digest, expected_system_id):
    kind = FAULT_RUN_KIND[run]
    if not isinstance(rec, dict) or rec.get("kind") != kind:
        return [f"fault evidence for {run} is missing or of another kind"]
    if kind == "pause-application":
        return []     # its late-reply proof is per case in the executor summary, bound by the aggregate verdict
    if kind == "disconnect-egress":
        return [] if isinstance(rec.get("lease"), dict) else ["pre-send fault is not bound to a reserved lease"]
    why = []
    try:
        events, handoff = rec["events"], rec["handoff"]
        if fault_barrier.classify(events, handoff, rec["kill_wall"]) != fault_barrier.UNKNOWN_WINDOW:
            why.append("kill is not strictly after transport acknowledgement and before settlement")
        for event in events:
            l2r_protocol.witness_event(event)
        try:
            fault_barrier.require_same_cluster(rec["cluster_at_kill"], rec["cluster_at_recover"], handoff)
        except Refused:
            why.append("recovery did not act on the same cluster as the kill")
        if not (handoff["database"] == rec["database_id"] == expected_system_id):
            why.append("fault, evidence reader and SQL name different clusters")
        if rec["grant_sha256"] != approval_digest:
            why.append("recovery grant digest differs from the profile's approval digest")
        if rec["recovered_mono"] - rec["killed_mono"] < ENVIRONMENT["unknown_observation_seconds"]:
            why.append("recovery began before the full verified-kill observation window")
    except (KeyError, TypeError, l2r_protocol.ProtocolError):
        why.append("fault evidence is incomplete or malformed")
    return why


# --- per-profile cleanup record (vm.cleanup, consumed as recorded) -----------------------------------------------------
def verify_cleanup(rec, selector):
    try:
        opening, closed = rec["opening"], rec["closed"]
        units = invocation_map(rec["units"], opening["nonce"])
        if (set(opening) != {"version", "selector", "nonce", "owner_invocation"} or opening["version"] != 1
                or opening["selector"] != selector
                or units["owner"] != (f"dincharya-l2@{selector}.service", opening["owner_invocation"])):
            return ["cleanup record belongs to another grant or run"]
        if closed != {"status": "media-removed", "opening_sha256": digest(opening), "invocations_sha256": digest(units)}:
            return ["cleanup closing record is not bound to its opening and invocations"]
        verify_stopped(units, rec["readback"])
        return verify_profile_cleanup(rec["profile"], opening["nonce"])
    except (KeyError, TypeError, Refused):
        return ["cleanup record is missing, unverified or malformed"]


CLEAN_ROLE = {"unit_stopped": True, "qemu_exited": True, "connector_gone": True, "scratch": "removed"}


def verify_profile_cleanup(profile, nonce):
    """C1's `vm.cleanup.cleanup_profile` record: every process, connector, media and scratch witness must hold."""
    try:
        if (profile["version"] != 1 or profile["nonce"] != nonce or profile["status"] != "clean"
                or profile["recovery_closed"] is not True or profile["reasons"] != []
                or set(profile["roles"]) != {"app", "client"}):
            return ["cleanup process, connector or media witness is uncertain"]
        for role, row in profile["roles"].items():
            if ({k: row.get(k) for k in CLEAN_ROLE} != CLEAN_ROLE
                    or row.get("credential_media") not in ("zeroized-removed", "absent")):
                return [f"cleanup {role} witness is uncertain"]
        return []
    except (KeyError, TypeError, AttributeError):
        return ["cleanup record is missing, unverified or malformed"]


# --- aggregate ---------------------------------------------------------------------------------------------------------
def accept(profiles, manifest, binding):
    """The aggregate verdict. Never raises on bad evidence: every problem is a reason and the verdict is NOT-PASSED."""
    reasons, by_run = [], {}
    for p in profiles:
        if p.run in by_run:
            reasons.append(f"profile {p.run} appears twice")
        by_run[p.run] = p
    for run in e2e.MANDATORY_RUNS:
        if run not in by_run:
            reasons.append(f"profile {run} is missing")
    for run in sorted(set(by_run) - set(e2e.MANDATORY_RUNS)):
        reasons.append(f"profile {run} is not a mandatory run")
    try:
        verdict = e2e.level2_verdict([p.summary for p in profiles if p.run in e2e.MANDATORY_RUNS], manifest,
                                     binding=binding)
        for run, why in sorted(verdict["invalid_runs"].items()):
            reasons += [f"{run}: {item}" for item in why]
        for key in ("missing_runs", "uncovered_cases", "missing_categories", "not_live", "incomplete_runs",
                    "platform_only", "inconclusive"):
            if verdict[key]:
                reasons.append(f"{key}: {verdict[key]}")
        if not verdict["manifest_verified"]:
            reasons.append("manifest differs from the exact approved 24-case manifest")
    except e2e.PlanRefused as exc:
        verdict = None
        reasons.append(f"binding refused: {exc}")
    digests, nonces, aggregate = set(), set(), {}
    for run in e2e.MANDATORY_RUNS:
        p = by_run.get(run)
        if p is None:
            continue
        approval = (binding.get("approval_digests") or {}).get(run)
        system_id = p.database_id if isinstance(p.database_id, str) and p.database_id else None
        why = verify_cross_check(p.crosscheck, p.summary, system_id) if p.crosscheck else ["cross-check record missing"]
        why += verify_fault(run, p.fault, approval, system_id)
        cleanup = verify_cleanup(p.cleanup, approval) if p.cleanup else ["cleanup record missing"]
        reasons += [f"{run}: {item}" for item in why + cleanup]
        nonce = (p.cleanup or {}).get("opening", {}).get("nonce")
        if nonce in nonces:
            reasons.append(f"{run}: cleanup nonce reused by another profile")
        nonces.add(nonce)
        results = p.summary.get("results", [])
        aggregate[run] = {"approval_digest": approval, "provenance": p.summary.get("provenance"),
                          "results": {r.get("id"): digest(r) for r in results},
                          "updates": list(p.summary.get("updates", [])),
                          "cleanup_sha256": digest(p.cleanup or {}), "crosscheck_sha256": digest(p.crosscheck or {}),
                          "fault_sha256": digest(p.fault or {})}
    live = bool(by_run) and all(p.summary.get("provenance") == "live" for p in by_run.values())
    ok = not reasons and verdict is not None and verdict["level2"] == "PASS" and live
    body = {"schema": SCHEMA, "candidate": binding.get("candidate"), "manifest_sha256": binding.get("manifest_sha256"),
            "profiles": aggregate, "offline_cases": verdict["offline_cases"] if verdict else [],
            "evidence_class": LIVE_CLASS if live else LOGIC_CLASS, "verdict": PASS if ok else NOT_PASSED,
            "reasons": reasons if live else reasons + ["no live provenance: logic-only evidence is never Level 2"]}
    try:
        body["aggregate_sha256"] = digest(body)
    except (ValueError, TypeError):
        body["aggregate_sha256"] = None
        body["verdict"] = NOT_PASSED
    return body
