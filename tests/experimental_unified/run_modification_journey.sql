-- EXPERIMENTAL / NOT EXECUTED. Unified native group: the END-TO-END MODIFICATION JOURNEY of a civil rule (e0035_06 enumerator).
-- Run after run_rule_transitions.sql on the same fresh disposable candidate, as a superuser (psql -X -v ON_ERROR_STOP=1).
-- Real gateway sequence: beta.ui_change_draft (or its duration-aware sibling beta.ui_change_revision_v2), beta.ui_finish (preview
-- acknowledgement), beta.offer_override, beta.journal_approval_binding / beta.journal_override_binding (gateway session),
-- beta.attest_journal_intent (attestor session), then beta.journal_decide, which routes an override intent to
-- beta.journal_decide_override and an ordinary one to beta.ui_decide_v2 (beta.ui_decide itself is revoked from the gateway by 0019,
-- so the journaled router is the real gateway equivalent). The civil_enumerate of e0035_06 excludes the source by real occurrence id.
-- Every scenario is its own transaction that ends in ROLLBACK. A failed check prints FAIL and raises T0001, which stops the run.
-- Fixture-only writes (documented, never the asserted action): the source rule and its projection (t_u.mk_source, t_u.mk_active_rule),
-- the stranger partner occurrence (t_lr.put_occ) and the intent with a corrupted receipt (jsonb_set on the real binding).
-- Refusals returned as a status value ('expired') are not rejections; the raised SQLSTATEs are 42501 (journal intent) and P2105
-- (override offer unavailable).
--
-- @@BEGIN-GENERATED-HEADER
-- EXPECTED LABELS (21):
--   UT-journey-draft-binds-the-pending-replacement-to-its-source-revision
--   UT-journey-preview-acknowledgement-records-the-origin-message
--   UT-journey-source-occurrence-is-excluded-by-its-real-identity
--   UT-journey-source-only-overlap-needs-no-override-offer
--   UT-journey-intent-with-a-foreign-receipt-is-rejected-42501
--   UT-journey-foreign-receipt-wrote-nothing
--   UT-journey-matching-receipt-approves-the-replacement
--   UT-journey-replacement-is-active-at-the-source-start-and-the-source-is-cancelled
--   UT-journey-approval-journals-the-preview-receipt-of-the-replacement
--   UT-journey-source-reminders-are-cancelled-and-the-replacement-has-its-own
--   UT-journey-override-offer-discloses-the-stranger-and-never-the-source
--   UT-journey-override-intent-with-a-foreign-receipt-is-rejected-42501
--   UT-journey-foreign-override-receipt-wrote-nothing
--   UT-journey-matching-override-receipt-approves-the-replacement
--   UT-journey-override-approval-stamps-only-the-stranger-overlap-and-leaves-the-stranger-unchanged
--   UT-journey-draft-against-a-stale-source-revision-returns-no-draft
--   UT-journey-stale-draft-request-wrote-nothing
--   UT-journey-second-draft-is-approved-and-replaces-the-source
--   UT-journey-stale-draft-is-expired-when-decided-after-the-source-changed
--   UT-journey-stale-draft-writes-no-occurrence-and-keeps-the-approved-replacement
--   UT-journey-override-offer-for-a-stale-draft-is-rejected-P2105
-- EXPECTED REJECTIONS (label -> SQLSTATE; refusals returned as a status value are not rejections):
--   UT-journey-intent-with-a-foreign-receipt-is-rejected-42501 -> 42501
--   UT-journey-override-intent-with-a-foreign-receipt-is-rejected-42501 -> 42501
--   UT-journey-override-offer-for-a-stale-draft-is-rejected-P2105 -> P2105
-- @@END-GENERATED-HEADER
\set ON_ERROR_STOP on

-- A. replace a civil rule at the SAME start: ui_change_draft, preview acknowledgement, then the journaled decision. The source
-- occurrence is excluded by its real id (no override offer), a foreign receipt is refused, the matching receipt approves.
BEGIN;
\ir _unified_prelude.sql
\ir _journey_fixtures.sql
SELECT t_u.mk_source('ja',20,time '10:00') AS src \gset
SELECT o.id AS osrc FROM beta.occurrence o WHERE o.rule=:'src'::uuid \gset
SELECT (t_lr.ist_today()+20)::text AS day \gset
:gw
SELECT beta.acquire() AS gw_ok \gset
SELECT t_u.draft_change('ja-d',840001,:'src'::uuid,'replace','Moved','once',:'day'::date,time '10:00',ARRAY[0]);
:su
SELECT split_part(val,'|',1) AS np, split_part(val,'|',2) AS tk FROM t_lr.obs WHERE lbl='ja-d' \gset
SELECT t_lr.chk('UT-journey-draft-binds-the-pending-replacement-to-its-source-revision',
 (SELECT got FROM t_lr.obs WHERE lbl='ja-d')='none'
 AND EXISTS(SELECT 1 FROM beta.ui_change c WHERE c.proposal=:'np'::uuid AND c.target=:'src'::uuid AND c.action='replace'
   AND c.revision=(SELECT revision FROM beta.proposal WHERE id=:'src'::uuid))
 AND (SELECT state FROM beta.proposal WHERE id=:'np'::uuid)='pending'
 AND (SELECT state FROM beta.proposal WHERE id=:'src'::uuid)='active');
:gw
SELECT t_u.finish_preview('ja-f',:'tk'::uuid,830001);
:su
SELECT t_lr.chk('UT-journey-preview-acknowledgement-records-the-origin-message',
 (SELECT val FROM t_lr.obs WHERE lbl='ja-f')='true'
 AND EXISTS(SELECT 1 FROM beta.ui_call c WHERE c.proposal=:'np'::uuid AND c.method='sendMessage' AND c.state='received'
   AND c.chat=9001 AND c.message=830001));
SELECT t_lr.chk('UT-journey-source-occurrence-is-excluded-by-its-real-identity',
 (SELECT e.cand_self_excluded FROM beta.civil_enumerate(t_lr.cur(:'np'::uuid),:'src'::uuid,now()) e
   WHERE e.cand_day=t_lr.ist_today()+20)=ARRAY[:osrc]::bigint[]
 AND (SELECT e.conflict_with FROM beta.civil_enumerate(t_lr.cur(:'np'::uuid),:'src'::uuid,now()) e
   WHERE e.cand_day=t_lr.ist_today()+20)='{}'::bigint[]
 AND (SELECT e.conflict_with FROM beta.civil_enumerate(t_lr.cur(:'np'::uuid),NULL,now()) e
   WHERE e.cand_day=t_lr.ist_today()+20)=ARRAY[:osrc]::bigint[]);
:gw
SELECT t_u.ovr_offer('ja-o',:'np'::uuid);
:su
SELECT t_lr.chk('UT-journey-source-only-overlap-needs-no-override-offer',
 (SELECT val FROM t_lr.obs WHERE lbl='ja-o')='norow' AND NOT EXISTS(SELECT 1 FROM beta.override_offer));
:gw
SELECT beta.journal_approval_binding(9001,9002,:'np'::uuid,830001,true)::text AS bind \gset
:su
SELECT jsonb_set(:'bind'::jsonb,'{evidence,receipt_sha256}',to_jsonb(repeat('f',64)))::text AS badbind \gset
SELECT t_lr.state_digest() AS sd0 \gset
\set op1 '00000000-0000-4c36-8000-000000000001'
\set op2 '00000000-0000-4c36-8000-000000000002'
:at
SELECT t_u.attest_raw(:'op1'::uuid,'approval_consumption',:'badbind');
:su
:gw
SELECT t_u.jdecide('ja-bad',:'op1'::uuid,:'np'::uuid,830001,true);
:su
SELECT t_lr.expect('UT-journey-intent-with-a-foreign-receipt-is-rejected-42501','ja-bad','42501','%fresh exact journal intent%');
SELECT t_lr.chk('UT-journey-foreign-receipt-wrote-nothing',
 t_lr.state_digest()=:'sd0' AND NOT EXISTS(SELECT 1 FROM beta.journal_operation)
 AND (SELECT state FROM beta.proposal WHERE id=:'src'::uuid)='active'
 AND (SELECT state FROM beta.proposal WHERE id=:'np'::uuid)='pending');
:at
SELECT t_u.attest_raw(:'op2'::uuid,'approval_consumption',:'bind');
:su
:gw
SELECT t_u.jdecide('ja-ok',:'op2'::uuid,:'np'::uuid,830001,true);
:su
SELECT t_lr.expect_val('UT-journey-matching-receipt-approves-the-replacement','ja-ok','replaced');
SELECT t_lr.chk('UT-journey-replacement-is-active-at-the-source-start-and-the-source-is-cancelled',
 (SELECT state FROM beta.proposal WHERE id=:'np'::uuid)='active'
 AND (SELECT state FROM beta.proposal WHERE id=:'src'::uuid)='cancelled'
 AND (SELECT count(*) FROM beta.occurrence o WHERE o.rule=:'np'::uuid AND o.enabled AND o.override_offer IS NULL
      AND o.starts=(SELECT s.starts FROM beta.occurrence s WHERE s.id=:osrc))=1
 AND NOT (SELECT enabled FROM beta.occurrence WHERE id=:osrc));
SELECT t_lr.chk('UT-journey-approval-journals-the-preview-receipt-of-the-replacement',
 (SELECT outcome FROM beta.journal_operation WHERE operation=:'op2'::uuid)='replaced'
 AND (SELECT j.binding_text::jsonb->'evidence'->>'receipt_sha256' FROM beta.journal_intent j WHERE j.operation=:'op2'::uuid)
   =(SELECT encode(sha256(convert_to(concat_ws(':','preview-v1',c.id,c.chat,c.message),'UTF8')),'hex')
     FROM beta.ui_call c WHERE c.proposal=:'np'::uuid AND c.method='sendMessage')
 AND NOT EXISTS(SELECT 1 FROM beta.journal_operation WHERE operation=:'op1'::uuid));
SELECT t_lr.chk('UT-journey-source-reminders-are-cancelled-and-the-replacement-has-its-own',
 t_lr.slot_count(:'src'::uuid,'pending')=0 AND t_lr.slot_count(:'src'::uuid,'cancelled')=1
 AND t_lr.slot_count(:'np'::uuid,'pending')=1);
ROLLBACK;

-- B. replace a weekly civil rule with a shifted overlapping series while a stranger also overlaps: the override offer discloses the
-- stranger and never the source; the journaled approval stamps only the stranger overlap. Drafted through ui_change_revision_v2
-- (the sibling of ui_change_draft that carries a duration), because the source has one.
BEGIN;
\ir _unified_prelude.sql
\ir _journey_fixtures.sql
SELECT t_u.mk_active_rule('jb',20,time '10:00') AS src \gset
SELECT t_u.add_partner('jb','jb-x',time '10:40') AS xocc \gset
SELECT (t_lr.ist_today()+20)::text AS day \gset
SELECT revision AS srev FROM beta.proposal WHERE id=:'src'::uuid \gset
SELECT count(*) AS nsrc FROM beta.occurrence WHERE rule=:'src'::uuid AND enabled \gset
:gw
SELECT beta.acquire() AS gw_ok \gset
SELECT t_u.draft_change_rev('jb-d',840011,:'src'::uuid,:srev,'replace','Shifted','weekly',:'day'::date,time '10:15',ARRAY[15],30);
:su
SELECT split_part(val,'|',1) AS np, split_part(val,'|',2) AS tk FROM t_lr.obs WHERE lbl='jb-d' \gset
:gw
SELECT t_u.finish_preview('jb-f',:'tk'::uuid,830011);
SELECT t_u.ovr_offer('jb-o',:'np'::uuid);
:su
SELECT split_part(val,'|',1) AS o, split_part(val,'|',2) AS pc FROM t_lr.obs WHERE lbl='jb-o' \gset
SELECT t_lr.chk('UT-journey-override-offer-discloses-the-stranger-and-never-the-source',
 (SELECT val FROM t_lr.obs WHERE lbl='jb-f')='true' AND :'pc'='1'
 AND (SELECT count(*) FROM beta.override_pair p WHERE p.offer=:'o'::uuid)=1
 AND EXISTS(SELECT 1 FROM beta.override_pair p WHERE p.offer=:'o'::uuid AND p.partner_occurrence=:xocc)
 AND NOT EXISTS(SELECT 1 FROM beta.override_pair p JOIN beta.occurrence q ON q.id=p.partner_occurrence
   WHERE p.offer=:'o'::uuid AND q.rule=:'src'::uuid));
:gw
SELECT beta.journal_override_binding(9001,9002,:'o'::uuid,830011)::text AS bind \gset
:su
SELECT jsonb_set(:'bind'::jsonb,'{evidence,receipt_sha256}',to_jsonb(repeat('f',64)))::text AS badbind \gset
SELECT t_lr.state_digest() AS sd0 \gset
\set op1 '00000000-0000-4c36-8000-000000000003'
\set op2 '00000000-0000-4c36-8000-000000000004'
:at
SELECT t_u.attest_raw(:'op1'::uuid,'approval_consumption',:'badbind');
:su
:gw
SELECT t_u.jdecide('jb-bad',:'op1'::uuid,:'np'::uuid,830011,true);
:su
SELECT t_lr.expect('UT-journey-override-intent-with-a-foreign-receipt-is-rejected-42501','jb-bad','42501','%fresh exact journal intent%');
SELECT t_lr.chk('UT-journey-foreign-override-receipt-wrote-nothing',
 t_lr.state_digest()=:'sd0' AND NOT EXISTS(SELECT 1 FROM beta.journal_operation)
 AND (SELECT state FROM beta.override_offer WHERE id=:'o'::uuid)='offered'
 AND (SELECT state FROM beta.proposal WHERE id=:'np'::uuid)='pending');
:at
SELECT t_u.attest_raw(:'op2'::uuid,'approval_consumption',:'bind');
:su
:gw
SELECT t_u.jdecide('jb-ok',:'op2'::uuid,:'np'::uuid,830011,true);
:su
SELECT t_lr.expect_val('UT-journey-matching-override-receipt-approves-the-replacement','jb-ok','replaced');
SELECT t_lr.chk('UT-journey-override-approval-stamps-only-the-stranger-overlap-and-leaves-the-stranger-unchanged',
 (SELECT count(*) FROM beta.occurrence o WHERE o.rule=:'np'::uuid AND o.enabled)=:nsrc
 AND (SELECT count(*) FROM beta.occurrence o WHERE o.rule=:'np'::uuid AND o.override_offer=:'o'::uuid)=1
 AND EXISTS(SELECT 1 FROM beta.occurrence q WHERE q.id=:xocc AND q.enabled AND q.override_offer IS NULL AND q.generation=1)
 AND (SELECT state FROM beta.override_offer WHERE id=:'o'::uuid)='consumed'
 AND (SELECT outcome FROM beta.journal_operation WHERE operation=:'op2'::uuid)='replaced'
 AND (SELECT state FROM beta.proposal WHERE id=:'src'::uuid)='cancelled'
 AND NOT EXISTS(SELECT 1 FROM beta.occurrence s WHERE s.rule=:'src'::uuid AND s.enabled AND s.starts>now()));
ROLLBACK;

-- C. stale drafts: a draft against an out-of-date source revision is refused, and a pending draft is expired once another
-- replacement of the same source has been approved.
BEGIN;
\ir _unified_prelude.sql
\ir _journey_fixtures.sql
SELECT t_u.mk_source('jc',20,time '10:00') AS src \gset
SELECT (t_lr.ist_today()+20)::text AS day \gset
SELECT revision AS srev FROM beta.proposal WHERE id=:'src'::uuid \gset
SELECT t_lr.state_digest() AS sd0, (SELECT count(*) FROM beta.proposal) AS np0, (SELECT count(*) FROM beta.ui_call) AS uc0 \gset
:gw
SELECT beta.acquire() AS gw_ok \gset
SELECT t_u.draft_change_rev('jc-s',840021,:'src'::uuid,:srev+5,'replace','Late','once',:'day'::date,time '10:00',ARRAY[0],NULL);
:su
SELECT t_lr.expect_val('UT-journey-draft-against-a-stale-source-revision-returns-no-draft','jc-s','norow');
SELECT t_lr.chk('UT-journey-stale-draft-request-wrote-nothing',
 t_lr.state_digest()=:'sd0' AND (SELECT count(*) FROM beta.proposal)=:np0 AND (SELECT count(*) FROM beta.ui_call)=:uc0);
:gw
SELECT t_u.draft_change('jc-1',840022,:'src'::uuid,'replace','First','once',:'day'::date,time '10:00',ARRAY[0]);
SELECT t_u.draft_change('jc-2',840023,:'src'::uuid,'replace','Second','once',:'day'::date,time '10:00',ARRAY[0]);
:su
SELECT split_part(val,'|',1) AS np1, split_part(val,'|',2) AS tk1 FROM t_lr.obs WHERE lbl='jc-1' \gset
SELECT split_part(val,'|',1) AS np2, split_part(val,'|',2) AS tk2 FROM t_lr.obs WHERE lbl='jc-2' \gset
:gw
SELECT t_u.finish_preview('jc-f1',:'tk1'::uuid,830021);
SELECT t_u.finish_preview('jc-f2',:'tk2'::uuid,830022);
SELECT beta.journal_approval_binding(9001,9002,:'np2'::uuid,830022,true)::text AS bind2 \gset
:su
\set op2 '00000000-0000-4c36-8000-000000000005'
:at
SELECT t_u.attest_raw(:'op2'::uuid,'approval_consumption',:'bind2');
:su
:gw
SELECT t_u.jdecide('jc-ok',:'op2'::uuid,:'np2'::uuid,830022,true);
SELECT beta.journal_approval_binding(9001,9002,:'np1'::uuid,830021,true)::text AS bind1 \gset
:su
SELECT t_lr.expect_val('UT-journey-second-draft-is-approved-and-replaces-the-source','jc-ok','replaced');
\set op1 '00000000-0000-4c36-8000-000000000006'
:at
SELECT t_u.attest_raw(:'op1'::uuid,'approval_consumption',:'bind1');
:su
SELECT (SELECT count(*) FROM beta.occurrence) AS oc1, (SELECT count(*) FROM beta.slot) AS sl1 \gset
:gw
SELECT t_u.jdecide('jc-stale',:'op1'::uuid,:'np1'::uuid,830021,true);
SELECT t_u.ovr_offer('jc-o',:'np1'::uuid);
:su
SELECT t_lr.expect_val('UT-journey-stale-draft-is-expired-when-decided-after-the-source-changed','jc-stale','expired');
SELECT t_lr.chk('UT-journey-stale-draft-writes-no-occurrence-and-keeps-the-approved-replacement',
 (SELECT count(*) FROM beta.occurrence)=:oc1 AND (SELECT count(*) FROM beta.slot)=:sl1
 AND (SELECT state FROM beta.proposal WHERE id=:'np1'::uuid)='expired'
 AND (SELECT state FROM beta.proposal WHERE id=:'np2'::uuid)='active'
 AND NOT EXISTS(SELECT 1 FROM beta.occurrence o WHERE o.rule=:'np1'::uuid)
 AND (SELECT count(*) FROM beta.occurrence o WHERE o.rule=:'np2'::uuid AND o.enabled)=1
 AND (SELECT outcome FROM beta.journal_operation WHERE operation=:'op1'::uuid)='expired');
SELECT t_lr.expect('UT-journey-override-offer-for-a-stale-draft-is-rejected-P2105','jc-o','P2105','%override offer unavailable%');
ROLLBACK;
