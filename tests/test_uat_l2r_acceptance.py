"""TEST-INFRA-02 track C2: automated 24-case L2R acceptance harness and the fail-closed aggregate.

LOGIC ONLY. The harness drives all 24 manifest cases (23 live-shaped cases over three run profiles plus the named offline
foreign-actor case) through `vmhost.drive`, a real HMAC-framed guest channel, the real client and app guest handlers, the
real schema validators and the shared executor. The Telegram account, the application, PostgreSQL and the process
controller are invented fakes. Its output carries fake-transport provenance, is never Level 2 evidence and can never be PASS:
mocked transport does not satisfy Level 2. `as_live` relabels a harness run solely to exercise the aggregate's positive
path and every one of its refusals."""
import contextlib
import copy
import io
import unittest
from unittest.mock import patch

from tests import test_uat_isolated_telegram_e2e as base
from tests import uat_l2r_world as world
from tools.uat.isolated.telegram import e2e, l2r_acceptance, vmhost
from tools.uat.isolated.vm import digest

RUNS = e2e.MANDATORY_RUNS


class Cached:
    """Each profile is driven once for the whole module (three real executor runs)."""
    manifest = world.harness_manifest()
    harnesses, evidence = {}, {}

    @classmethod
    def build(cls, test):
        if not cls.evidence:
            for run in RUNS:
                h = world.Harness(test, run, manifest=cls.manifest)
                h.drive()
                cls.harnesses[run], cls.evidence[run] = h, world.profile_evidence(h)
        return cls


class Harness24(unittest.TestCase):
    def setUp(self):
        self.c = Cached.build(self)

    def test_all_24_cases_run_automatically_through_the_shared_executor(self):
        manifest = self.c.manifest
        expected_ids = [c["id"] for c in manifest["cases"]]
        self.assertEqual(len(expected_ids), 24)
        ran = []
        for run in RUNS:
            summary = self.c.evidence[run].summary
            self.assertEqual([r["id"] for r in summary["results"]], manifest["runs"][run])
            self.assertEqual(summary["run_verdict"], "COMPLETE", (run, summary["results"]))
            self.assertEqual({r["state"] for r in summary["results"]}, {"FAKE-PASS"})
            self.assertEqual(summary["provenance"], "fake-transport")
            ran += [r["id"] for r in summary["results"]]
        self.assertEqual(set(ran) | {"L2-FOREIGN-ACTOR"}, set(expected_ids))
        self.assertEqual(manifest["runs"]["offline"], ["L2-FOREIGN-ACTOR"])
        foreign = next(c for c in manifest["cases"] if c["id"] == "L2-FOREIGN-ACTOR")
        self.assertEqual((foreign["evidence"], foreign["steps"]), ("offline-negative-evidence", []))
        self.assertNotIn("L2-FOREIGN-ACTOR", ran)

    def test_each_profile_runs_under_its_own_grant_with_one_consecutive_update_ledger(self):
        digests = set()
        for run in RUNS:
            summary = self.c.evidence[run].summary
            self.assertEqual(summary["binding"]["run"], run)
            self.assertEqual(summary["binding"]["approval_digest"], self.c.harnesses[run].admission.selector)
            digests.add(summary["binding"]["approval_digest"])
            updates = summary["updates"]
            self.assertTrue(updates and all(b == a + 1 for a, b in zip(updates, updates[1:])), run)
        self.assertEqual(len(digests), 3)

    def test_the_presend_profile_quarantines_and_never_resends(self):
        result = self.c.evidence["fault-presend"].summary["results"][1]
        self.assertEqual(result["fault"]["terminal"], "uncertain")
        self.assertIs(result["fault"]["retryable"], False)
        self.assertEqual(result["fault"]["post_recovery_deliveries"], 0)
        self.assertTrue(result["fault"]["no_resend"] and result["fault"]["no_delivery"])

    def test_a_reminder_is_delivered_exactly_once_as_the_client_counts_it(self):
        rec = self.c.evidence["main"].crosscheck
        self.assertEqual(len(rec["delivered_ids"]), 1)
        seen = [row[0] for row in rec["observed"]]
        self.assertEqual(seen.count(rec["delivered_ids"][0]), 1)
        self.assertEqual(len(seen), len(set(seen)))

    def test_the_mocked_run_is_logic_only_and_the_aggregate_never_passes_it(self):
        evidence = [self.c.evidence[r] for r in RUNS]
        binding = world.binding_for(self.c.manifest, evidence)
        with patch.object(e2e, "load_manifest", return_value=(self.c.manifest, binding["manifest_sha256"])):
            aggregate = l2r_acceptance.accept(evidence, self.c.manifest, binding)
        self.assertEqual((aggregate["verdict"], aggregate["evidence_class"]),
                         (l2r_acceptance.NOT_PASSED, l2r_acceptance.LOGIC_CLASS))
        self.assertTrue(any("not live" in r or "no live provenance" in r for r in aggregate["reasons"]))

    def test_mock_and_fake_ops_never_claim_live_provenance_only_the_native_adapter_marker_does(self):
        self.assertEqual(self.c.harnesses["main"].ports.token, None)
        self.assertEqual(e2e.provenance(self.c.harnesses["main"].ports), "fake-transport")
        native = world.Harness(self, "fault-presend", manifest=self.c.manifest, native=True)
        native.drive()
        self.assertIs(native.ports.token, vmhost.LIVE_TOKEN)
        self.assertEqual(native.summary["provenance"], "live")     # the marker class is the only reviewed way to this
        self.assertFalse(vmhost.NativeOps.__dict__.get("__call__"))
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(vmhost.main(), 65)                     # and the CLI never constructs one: exit-65 fence kept

    def test_manifest_v5_has_no_ambiguous_rule_match_fragment(self):
        # Manifest v4 titled the monthly rule `rent review {tag}`, which also contains the
        # modify/cancel match fragment `review {tag}`; v5 renames it `rent {tag}`.
        real, _ = e2e.load_manifest(world.ROOT)
        self.assertEqual(real["version"], 5)
        self.assertEqual(real, self.c.manifest)
        titles = {c["id"]: c["rule"]["title_contains"] for c in real["cases"] if c.get("rule")}
        for case in real["cases"]:
            for step in case["steps"]:
                if "match" in step:
                    owners = [cid for cid, title in titles.items()
                              if step["match"] in title and cid not in (case["id"],)]
                    with self.subTest(case=case["id"], match=step["match"]):
                        self.assertLessEqual(len(owners), 1)
        h = world.Harness(self, "main", manifest=real)
        h.drive()
        modify = next(r for r in h.summary["results"] if r["id"] == "L2-MODIFY-CANCEL")
        self.assertEqual(modify["state"], "FAKE-PASS")


class Correlation(unittest.TestCase):
    """Requirement 5: delivery and reply correlation through the guest agents, bound to exact origin, content digest, chat
    and version, with every wait on ONE host monotonic run deadline. Each substitution is made on the bot-side facts the
    app guest reports; none may pass."""

    def drive(self, tamper_facts=None, deadline=50000):
        class W(world.ManifestWorld):
            def facts(self):
                facts = super().facts()
                if tamper_facts:
                    tamper_facts(facts)
                return facts
        h = world.Harness(self, "fault-presend", manifest=Cached.manifest, world_cls=W)
        from unittest.mock import patch as _patch
        real = vmhost.VmPorts

        def capture(*a, **k):
            h.ports = real(*a, **k)
            return h.ports
        with _patch.object(vmhost, "VmPorts", capture):
            h.summary = vmhost.drive(h.ops, h.guest, h.admission, h.manifest, h.clocks, h.clock.mono + deadline)
        return h

    def not_passed(self, h):
        states = [r["state"] for r in h.summary["results"]]
        self.assertFalse(all(state == "FAKE-PASS" for state in states), states)
        self.assertEqual(h.summary["run_verdict"], "INCOMPLETE")
        return states

    def test_the_unmodified_correlation_passes_so_each_substitution_below_is_the_cause(self):
        h = self.drive()
        self.assertEqual({r["state"] for r in h.summary["results"]}, {"FAKE-PASS"})
        self.assertEqual(h.summary["domain_equality"], "proven")

    def test_a_substituted_callback_origin_never_passes(self):
        def origin(facts):
            for update in facts["updates"]:
                if update["kind"] == "callback":
                    update["message_id"] += 7
        self.not_passed(self.drive(origin))

    def test_a_substituted_content_digest_never_passes(self):
        def digest_(facts):
            for sent in facts["sent"]:
                sent["text_sha256"] = "0" * 64
        self.not_passed(self.drive(digest_))

    def test_a_receipt_in_another_chat_never_passes(self):
        def chat(facts):
            for sent in facts["sent"]:
                sent["chat_id"] += 1
        self.not_passed(self.drive(chat))

    def test_an_edit_bound_to_another_content_version_never_passes(self):
        def version(facts):
            for sent in facts["sent"]:
                if sent["method"] == "editMessageText":
                    sent["text_sha256"] = "1" * 64
        self.not_passed(self.drive(version))

    def test_a_send_that_maps_to_no_bot_side_update_never_passes(self):
        def silent(facts):
            facts["updates"] = [u for u in facts["updates"] if u["kind"] != "message"]
        self.not_passed(self.drive(silent))

    def test_every_guest_call_is_bounded_by_the_one_host_monotonic_run_deadline(self):
        h = world.Harness(self, "fault-presend", manifest=Cached.manifest)
        seen, real_call = [], h.guest.call
        limit = h.clock.mono + 50000

        def record(role, command, args, deadline):
            seen.append((role, command, deadline))
            return real_call(role, command, args, deadline)
        h.guest.call = record
        h.drive()
        self.assertTrue(seen and all(deadline <= limit + 1 for _, _, deadline in seen))
        self.assertEqual(h.summary["run_verdict"], "COMPLETE")

    def test_a_run_deadline_that_cannot_cover_the_waits_stops_the_run_never_passes(self):
        h = self.drive(deadline=300)
        states = self.not_passed(h)
        self.assertTrue(any(state != "FAKE-PASS" for state in states))


class Aggregate(unittest.TestCase):
    """Requirement 12: any missing, extra, refused or inconsistent element fails the aggregate."""

    def setUp(self):
        self.c = Cached.build(self)
        self.live = {r: world.as_live(self.c.evidence[r]) for r in RUNS}
        self.manifest = self.c.manifest

    def accept(self, mutate=None, *, manifest=None, drop=()):
        evidence = copy.deepcopy([self.live[r] for r in RUNS if r not in drop])
        binding = world.binding_for(self.manifest, [self.live[r] for r in RUNS])
        if mutate:
            mutate({e.run: e for e in evidence})
        manifest = manifest or self.manifest
        with patch.object(e2e, "load_manifest", return_value=(self.manifest, binding["manifest_sha256"])):
            return l2r_acceptance.accept(evidence, manifest, binding)

    def refused(self, mutate, expected, **kw):
        aggregate = self.accept(mutate, **kw)
        self.assertEqual(aggregate["verdict"], l2r_acceptance.NOT_PASSED, aggregate["reasons"])
        self.assertTrue(any(expected in reason for reason in aggregate["reasons"]), (expected, aggregate["reasons"]))
        return aggregate

    def test_a_complete_consistent_evidence_set_passes_and_binds_everything(self):
        aggregate = self.accept()
        self.assertEqual((aggregate["verdict"], aggregate["reasons"]), (l2r_acceptance.PASS, []))
        self.assertEqual(aggregate["evidence_class"], l2r_acceptance.LIVE_CLASS)
        self.assertEqual(aggregate["offline_cases"], ["L2-FOREIGN-ACTOR"])
        self.assertEqual(set(aggregate["profiles"]), set(RUNS))
        self.assertEqual(aggregate["candidate"], "b" * 40)
        self.assertEqual(aggregate["manifest_sha256"], world.binding_for(self.manifest, [self.live[r] for r in RUNS])["manifest_sha256"])
        for run, row in aggregate["profiles"].items():
            self.assertEqual(set(row["results"]), set(self.manifest["runs"][run]))
            self.assertEqual(row["approval_digest"], self.live[run].summary["binding"]["approval_digest"])
            self.assertEqual(row["cleanup_sha256"], digest(self.live[run].cleanup))
        self.assertEqual(aggregate["aggregate_sha256"], self.accept()["aggregate_sha256"])
        mutated = self.accept(lambda e: e["main"].summary["results"][0].update(extra="x"))
        self.assertNotEqual(mutated["aggregate_sha256"], aggregate["aggregate_sha256"])

    def test_a_missing_duplicate_or_extra_profile_fails(self):
        for run in RUNS:
            with self.subTest(run):
                self.refused(None, f"profile {run} is missing", drop=(run,))
        evidence = [copy.deepcopy(self.live["main"]), *[copy.deepcopy(self.live[r]) for r in RUNS]]
        binding = world.binding_for(self.manifest, [self.live[r] for r in RUNS])
        with patch.object(e2e, "load_manifest", return_value=(self.manifest, binding["manifest_sha256"])):
            aggregate = l2r_acceptance.accept(evidence, self.manifest, binding)
        self.assertEqual(aggregate["verdict"], l2r_acceptance.NOT_PASSED)
        self.assertTrue(any("appears twice" in r for r in aggregate["reasons"]))
        extra = copy.deepcopy(self.live["main"])
        extra.run = "offline"
        evidence = [*[copy.deepcopy(self.live[r]) for r in RUNS], extra]
        with patch.object(e2e, "load_manifest", return_value=(self.manifest, binding["manifest_sha256"])):
            aggregate = l2r_acceptance.accept(evidence, self.manifest, binding)
        self.assertTrue(any("not a mandatory run" in r for r in aggregate["reasons"]))

    def test_an_extra_missing_or_reordered_case_fails(self):
        self.refused(lambda e: e["main"].summary["results"].pop(5), "case ids differ")
        self.refused(lambda e: e["main"].summary["results"].append(copy.deepcopy(e["main"].summary["results"][0])),
                     "case ids differ")
        self.refused(lambda e: e["fault-unknown"].summary["results"].append(
            {"id": "L2-FOREIGN-ACTOR", "state": "PASS"}), "case ids differ")
        self.refused(lambda e: e["main"].summary["results"].reverse(), "case ids differ")
        reduced = copy.deepcopy(self.manifest)
        reduced["cases"] = [c for c in reduced["cases"] if c["id"] != "L2-CLARIFY"]
        reduced["runs"]["main"].remove("L2-CLARIFY")
        self.refused(None, "manifest differs from the exact approved", manifest=reduced)

    def test_a_platform_refusal_or_a_labelled_non_pass_can_never_pass(self):
        steps = lambda e: e["main"].summary["results"][12]["steps"]      # noqa: E731  (L2-DUPLICATE-CALLBACK)
        self.refused(lambda e: steps(e)[2].update(answer_level="platform-refused", update=None), "platform refusal")
        self.refused(lambda e: e["main"].summary["results"][14].update(state="PLATFORM-NEGATIVE"), "platform refusal")
        self.refused(lambda e: e["main"].summary["results"][3].update(state="INCONCLUSIVE"), "outcome INCONCLUSIVE")
        self.refused(lambda e: e["fault-presend"].summary.update(run_verdict="INCOMPLETE"), "not COMPLETE")

    def test_an_offline_case_can_never_be_a_live_pass_and_a_live_case_cannot_be_relabelled_offline(self):
        self.refused(lambda e: e["main"].summary["results"][0].update(state="OFFLINE-NEGATIVE"), "labelled offline")

    def test_missing_or_unverified_cleanup_fails_every_profile(self):
        for run in RUNS:
            with self.subTest(run):
                self.refused(lambda e, run=run: setattr(e[run], "cleanup", {}), "cleanup record missing")
                self.refused(lambda e, run=run: e[run].cleanup["readback"]["app"].update(populated=True), "cleanup record")
                self.refused(lambda e, run=run: e[run].cleanup["readback"]["client"].update(state="active"), "cleanup record")
                self.refused(lambda e, run=run: e[run].cleanup["closed"].update(status="open"), "closing record")
                self.refused(lambda e, run=run: e[run].cleanup["closed"].update(invocations_sha256="0" * 64), "closing record")
                self.refused(lambda e, run=run: e[run].cleanup["opening"].update(selector="0" * 64), "another grant")
                self.refused(lambda e, run=run: e[run].cleanup["readback"].pop("client"), "cleanup record")
                # C1 process/connector/media witnesses (cleanup_profile) are mandatory too.
                self.refused(lambda e, run=run: e[run].cleanup.pop("profile"), "cleanup record")
                self.refused(lambda e, run=run: e[run].cleanup["profile"].update(status="uncertain"), "uncertain")
                self.refused(lambda e, run=run: e[run].cleanup["profile"].update(nonce="0" * 32), "uncertain")
                self.refused(lambda e, run=run: e[run].cleanup["profile"]["roles"]["app"].update(connector_gone=False),
                             "witness is uncertain")
                self.refused(lambda e, run=run: e[run].cleanup["profile"]["roles"]["client"].update(
                    credential_media="unverified"), "witness is uncertain")

    def test_cleanup_that_belongs_to_another_profile_or_reuses_a_nonce_fails(self):
        self.refused(lambda e: setattr(e["fault-presend"], "cleanup", copy.deepcopy(e["main"].cleanup)), "another grant")
        def same_nonce(e):
            donor = copy.deepcopy(e["main"].cleanup)
            donor["opening"]["selector"] = e["fault-presend"].summary["binding"]["approval_digest"]
            e["fault-presend"].cleanup = donor
        aggregate = self.accept(same_nonce)
        self.assertEqual(aggregate["verdict"], l2r_acceptance.NOT_PASSED)

    def test_a_duplicate_user_visible_delivery_fails(self):
        def twice(e):
            rec = e["main"].crosscheck
            rec["observed"].append(list(rec["observed"][rec["sql_ids"].index(rec["delivered_ids"][0])]))
        self.refused(twice, "duplicate user-visible delivery")

        def resent_text(e):          # a second bot message carrying the same reminder text (a resend, as the client sees it)
            rec = e["main"].crosscheck
            first = rec["delivered_ids"][0]
            rec["delivered_ids"].append(first + 1000)
            rec["final_digests"][str(first + 1000)] = rec["final_digests"][str(first)]
        self.refused(resent_text, "more than once")

    def test_sql_journal_bot_and_client_receipts_must_agree(self):
        crosscheck = lambda e: e["main"].crosscheck       # noqa: E731
        self.refused(lambda e: crosscheck(e)["observed"].pop(), "never observed")
        self.refused(lambda e: crosscheck(e)["observed"].append([999999, "0" * 64]), "no receipt explains")
        self.refused(lambda e: crosscheck(e)["observed"][0].__setitem__(1, "0" * 64), "content digest")
        self.refused(lambda e: crosscheck(e)["sent_ids"].pop(), "SQL receipts and bot-side sends disagree")
        self.refused(lambda e: crosscheck(e)["sql_ids"].pop(), "SQL receipts and bot-side sends disagree")
        self.refused(lambda e: crosscheck(e)["update_ids"].pop(), "update ledger")
        self.refused(lambda e: e["main"].summary["updates"].pop(), "update ids do not match")
        self.refused(lambda e: crosscheck(e)["journal"].update(trusted_tip_sha256="0" * 64), "trusted tip")
        self.refused(lambda e: crosscheck(e)["journal"].update(status="authenticated_local"), "trusted tip")
        self.refused(lambda e: crosscheck(e).update(system_id="1234567"), "another database cluster")
        self.refused(lambda e: setattr(e["main"], "crosscheck", {}), "cross-check record missing")
        self.refused(lambda e: crosscheck(e).pop("journal"), "malformed")

    def test_an_unexplained_delivery_is_allowed_only_as_the_counted_unknown_outcome(self):
        unknown = lambda e: e["fault-unknown"]      # noqa: E731
        self.assertEqual(self.accept()["verdict"], l2r_acceptance.PASS)
        self.refused(lambda e: unknown(e).crosscheck["sent_ids"].append(777777), "disagree")
        self.refused(lambda e: unknown(e).summary["results"][1]["fault"].update(observed_deliveries=0), "disagree")

    def test_the_fault_and_recovery_evidence_is_re_derived_not_trusted(self):
        fault = lambda e: e["fault-unknown"].fault      # noqa: E731

        def reorder(e):                                  # kill-issued moved before the transport acknowledgement
            events = fault(e)["events"]
            events[1], events[3] = events[3], events[1]
            for seq, event in enumerate(events, 1):
                event["seq"] = seq
        self.refused(reorder, "strictly after transport acknowledgement")
        self.refused(lambda e: fault(e)["events"].insert(3, {**fault(e)["events"][0], "kind": "settlement-commit", "seq": 99}),
                     "strictly after")
        self.refused(lambda e: fault(e)["cluster_at_recover"].update(system_id="9977767"), "same cluster")
        self.refused(lambda e: fault(e)["cluster_at_recover"].update(postmaster_start_ticks=9), "same cluster")
        self.refused(lambda e: fault(e).update(grant_sha256="f" * 64), "approval digest")
        self.refused(lambda e: fault(e).update(database_id="1"), "different clusters")
        self.refused(lambda e: fault(e).update(recovered_mono=fault(e)["killed_mono"] + 10), "observation window")
        self.refused(lambda e: setattr(e["fault-unknown"], "fault", {}), "missing or of another kind")
        self.refused(lambda e: fault(e).pop("events"), "incomplete or malformed")
        self.refused(lambda e: e["fault-presend"].fault.update(lease=None), "reserved lease")
        self.refused(lambda e: e["fault-presend"].fault.update(kind="kill-application"), "another kind")
        self.refused(lambda e: e["main"].fault.update(kind="disconnect-egress"), "another kind")

    def test_the_binding_to_candidate_manifest_and_per_profile_grants_is_exact(self):
        evidence = [copy.deepcopy(self.live[r]) for r in RUNS]
        good = world.binding_for(self.manifest, evidence)
        for name, bad in {"candidate": good | {"candidate": "z" * 40},
                          "manifest digest": good | {"manifest_sha256": "0" * 64},
                          "run digests": good | {"approval_digests": {**good["approval_digests"], "main": "1" * 64}},
                          "missing digest": good | {"approval_digests": {"main": good["approval_digests"]["main"]}}}.items():
            with self.subTest(name), patch.object(e2e, "load_manifest", return_value=(self.manifest, good["manifest_sha256"])):
                aggregate = l2r_acceptance.accept(copy.deepcopy(evidence), self.manifest, bad)
                self.assertEqual(aggregate["verdict"], l2r_acceptance.NOT_PASSED)

    def test_a_lunar_date_not_from_the_independent_producer_and_a_reused_nonce_fail(self):
        self.refused(lambda e: e["main"].summary["results"][16]["steps"][1].pop("date_source"), "independent fixture producer")
        self.refused(lambda e: e["main"].summary["results"][3]["steps"][0].update(nonce=e["main"].summary["results"][3]["steps"][1]["nonce"]),
                     "nonce")


if __name__ == "__main__":
    unittest.main()
