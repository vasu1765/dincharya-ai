-- EXPERIMENTAL / NOT EXECUTED / NON-AUTHORITATIVE. Validator scenarios on archive contents BEFORE any fence. Synthetic only.
-- Every archive here has an unfenced authority and an empty recovery_epoch_fence: nothing has been disabled.
\set ON_ERROR_STOP on
\set QUIET on
\o /dev/null

-- R01 valid archived authorized overlaps: one elapsed pair and one future pair, each with a complete authorization chain.
SELECT rh_t.mk0034('rh_a01');
SELECT rh_t.occ('rh_a01',1,rh_t.rid(1),rh_t.t_past(),60);
SELECT rh_t.occ('rh_a01',2,rh_t.rid(2),rh_t.t_past()+interval '30 minutes',60);
SELECT rh_t.occ('rh_a01',3,rh_t.rid(3),rh_t.t_future(),60);
SELECT rh_t.occ('rh_a01',4,rh_t.rid(4),rh_t.t_future()+interval '30 minutes',60);
SELECT rh_t.occ('rh_a01',5,rh_t.rid(5),rh_t.t_future()+interval '3 hours',60);
SELECT rh_t.grant_overlap('rh_a01',1,2);
SELECT rh_t.grant_overlap('rh_a01',3,4);
SELECT rh_t.post_data('rh_a01');
SELECT rh_t.t_assert('R01a-valid-archived-authorized-overlaps-accepted',
 rh_t.overlap_count('rh_a01')=2 AND rh_t.vcount('rh_a01')=0
 AND NOT EXISTS(SELECT FROM rh_a01.recovery_epoch_fence));
SELECT rh_t.t_assert('R01b-valid-stamps-carry-complete-chain',
 (SELECT count(*) FROM rh_a01.occurrence WHERE override_offer IS NOT NULL)=2 AND rh_t.vcount('rh_a01','orphan_stamp')=0);

-- R02 an archived overlap with no authorization at all. Constraints absent (no post-data), as in a restore path lacking them.
SELECT rh_t.mk0034('rh_a02');
SELECT rh_t.occ('rh_a02',1,rh_t.rid(1),rh_t.t_past(),60);
SELECT rh_t.occ('rh_a02',2,rh_t.rid(2),rh_t.t_past(),60);
SELECT rh_t.occ('rh_a02',3,rh_t.rid(3),rh_t.t_future(),60);
SELECT rh_t.t_assert('R02a-invalid-archived-overlap-detected-pre-fence',
 rh_t.overlap_count('rh_a02')=1 AND rh_t.vcount('rh_a02','unauthorized_overlap','no_grant')=1 AND rh_t.vcount('rh_a02')=1
 AND NOT EXISTS(SELECT FROM rh_a02.recovery_epoch_fence));
-- The native post-data constraints refuse an UNSTAMPED overlap, so only stamped rows can reach the validator via pg_restore.
SELECT rh_t.mk0034('rh_a02b');
SELECT rh_t.occ('rh_a02b',1,rh_t.rid(1),rh_t.t_past(),60);
SELECT rh_t.occ('rh_a02b',2,rh_t.rid(2),rh_t.t_past(),60);
SELECT rh_t.t_expect('R02b-native-unique-index-refuses-unstamped-same-start-overlap',
 $$SELECT rh_t.post_data('rh_a02b')$$,'23505');
SELECT rh_t.mk0034('rh_a02c');
SELECT rh_t.occ('rh_a02c',1,rh_t.rid(1),rh_t.t_past(),60);
SELECT rh_t.occ('rh_a02c',2,rh_t.rid(2),rh_t.t_past()+interval '30 minutes',60);
SELECT rh_t.t_expect('R02c-native-exclusion-refuses-unstamped-duration-overlap',
 $$SELECT rh_t.post_data('rh_a02c')$$,'23P01');

-- R03 elapsed and future overlaps whose authorization is invalid.
SELECT rh_t.mk0034('rh_a03');
SELECT rh_t.occ('rh_a03',1,rh_t.rid(1),rh_t.t_past(),60);
SELECT rh_t.occ('rh_a03',2,rh_t.rid(2),rh_t.t_past()+interval '30 minutes',60);
SELECT rh_t.grant_overlap('rh_a03',1,2,'unconsumed');
SELECT rh_t.post_data('rh_a03');
SELECT rh_t.t_assert('R03a-elapsed-overlap-detected',
 (SELECT bool_and(starts<clock_timestamp()) FROM rh_a03.occurrence WHERE enabled)
 AND rh_t.overlap_count('rh_a03')=1 AND rh_t.vcount('rh_a03','unauthorized_overlap','offer_not_consumed')=1);
SELECT rh_t.mk0034('rh_a03b');
SELECT rh_t.occ('rh_a03b',1,rh_t.rid(1),rh_t.t_future(),60);
SELECT rh_t.occ('rh_a03b',2,rh_t.rid(2),rh_t.t_future()+interval '30 minutes',60);
SELECT rh_t.grant_overlap('rh_a03b',1,2,'digest');
SELECT rh_t.post_data('rh_a03b');
SELECT rh_t.t_assert('R03b-future-overlap-detected',
 (SELECT bool_and(starts>clock_timestamp()) FROM rh_a03b.occurrence WHERE enabled)
 AND rh_t.overlap_count('rh_a03b')=1 AND rh_t.vcount('rh_a03b','unauthorized_overlap','digest_mismatch')=1);

-- R04 authorization generation.
SELECT rh_t.mk0034('rh_a04');
SELECT rh_t.occ('rh_a04',1,rh_t.rid(1),rh_t.t_past(),60);
SELECT rh_t.occ('rh_a04',2,rh_t.rid(2),rh_t.t_past()+interval '30 minutes',60);
SELECT rh_t.grant_overlap('rh_a04',1,2,'gen');
SELECT rh_t.post_data('rh_a04');
SELECT rh_t.t_assert('R04a-incorrect-authorization-generation-in-pair-detected',
 rh_t.vcount('rh_a04','unauthorized_overlap','generation_mismatch')=1 AND rh_t.vcount('rh_a04')=1);
SELECT rh_t.mk0034('rh_a04b');
SELECT rh_t.occ('rh_a04b',1,rh_t.rid(1),rh_t.t_past(),60);
SELECT rh_t.occ('rh_a04b',2,rh_t.rid(2),rh_t.t_past()+interval '30 minutes',60);
SELECT rh_t.grant_overlap('rh_a04b',1,2);
SELECT rh_t.post_data('rh_a04b');
UPDATE rh_a04b.occurrence SET generation=2 WHERE id=2;   -- the row was re-enabled after the grant: a new enabling episode
SELECT rh_t.t_assert('R04b-later-enable-generation-invalidates-earlier-grant',
 rh_t.vcount('rh_a04b','unauthorized_overlap','generation_mismatch')=1
 AND rh_t.vcount('rh_a04b','orphan_stamp','generation_mismatch')=1);
SELECT rh_t.mk0034('rh_a04c');
SELECT rh_t.occ('rh_a04c',1,rh_t.rid(1),rh_t.t_past(),60);
SELECT rh_t.occ('rh_a04c',2,rh_t.rid(2),rh_t.t_past()+interval '30 minutes',60);
SELECT rh_t.grant_overlap('rh_a04c',1,2,'wrongstamp');
SELECT rh_t.post_data('rh_a04c');
SELECT rh_t.t_assert('R04c-forged-stamp-detected',
 rh_t.vcount('rh_a04c','unauthorized_overlap','stamp_mismatch')=1 AND rh_t.vcount('rh_a04c','orphan_stamp','no_grant')=1);

-- R05 journal evidence. Each archive is otherwise a valid grant.
SELECT rh_t.mk0034('rh_a05a');
SELECT rh_t.occ('rh_a05a',1,rh_t.rid(1),rh_t.t_past(),60);
SELECT rh_t.occ('rh_a05a',2,rh_t.rid(2),rh_t.t_past()+interval '30 minutes',60);
SELECT rh_t.grant_overlap('rh_a05a',1,2,'no_intent');
SELECT rh_t.post_data('rh_a05a');
SELECT rh_t.t_assert('R05a-missing-journal-intent-detected',
 rh_t.vcount('rh_a05a','unauthorized_overlap','journal_intent_missing')=1);
SELECT rh_t.mk0034('rh_a05b');
SELECT rh_t.occ('rh_a05b',1,rh_t.rid(1),rh_t.t_past(),60);
SELECT rh_t.occ('rh_a05b',2,rh_t.rid(2),rh_t.t_past()+interval '30 minutes',60);
SELECT rh_t.grant_overlap('rh_a05b',1,2,'no_marker');
SELECT rh_t.post_data('rh_a05b');
SELECT rh_t.t_assert('R05b-missing-journal-marker-detected',
 rh_t.vcount('rh_a05b','unauthorized_overlap','journal_marker_missing')=1);
SELECT rh_t.mk0034('rh_a05c');
SELECT rh_t.occ('rh_a05c',1,rh_t.rid(1),rh_t.t_past(),60);
SELECT rh_t.occ('rh_a05c',2,rh_t.rid(2),rh_t.t_past()+interval '30 minutes',60);
SELECT rh_t.grant_overlap('rh_a05c',1,2,'intent_digest');
SELECT rh_t.post_data('rh_a05c');
SELECT rh_t.t_assert('R05c-journal-binding-digest-mismatch-detected',
 rh_t.vcount('rh_a05c','unauthorized_overlap','journal_intent_missing')=1);
SELECT rh_t.mk0034('rh_a05d');
SELECT rh_t.occ('rh_a05d',1,rh_t.rid(1),rh_t.t_past(),60);
SELECT rh_t.occ('rh_a05d',2,rh_t.rid(2),rh_t.t_past()+interval '30 minutes',60);
SELECT rh_t.grant_overlap('rh_a05d',1,2,'marker_declined');
SELECT rh_t.post_data('rh_a05d');
SELECT rh_t.t_assert('R05d-non-accepting-journal-outcome-detected',
 rh_t.vcount('rh_a05d','unauthorized_overlap','journal_marker_missing')=1);

-- R06 a dump that omits an evidence table fails closed instead of reporting clean.
SELECT rh_t.mk0034('rh_a06a');
SELECT rh_t.occ('rh_a06a',1,rh_t.rid(1),rh_t.t_past(),60);
SELECT rh_t.occ('rh_a06a',2,rh_t.rid(2),rh_t.t_past()+interval '30 minutes',60);
SELECT rh_t.grant_overlap('rh_a06a',1,2);
SELECT rh_t.post_data('rh_a06a');
DROP TABLE rh_a06a.override_pair;
SELECT rh_t.t_assert('R06a-omitted-grant-table-detected',
 (SELECT count(*) FROM e0034_restore.violations('rh_a06a') WHERE kind='evidence_missing' AND reason LIKE 'override_pair.%')=10
 AND rh_t.vcount('rh_a06a','unauthorized_overlap')=0);
SELECT rh_t.mk0034('rh_a06b');
SELECT rh_t.occ('rh_a06b',1,rh_t.rid(1),rh_t.t_past(),60);
SELECT rh_t.occ('rh_a06b',2,rh_t.rid(2),rh_t.t_past()+interval '30 minutes',60);
SELECT rh_t.grant_overlap('rh_a06b',1,2);
SELECT rh_t.post_data('rh_a06b');
DROP TABLE rh_a06b.journal_operation;
SELECT rh_t.t_assert('R06b-omitted-journal-operation-table-detected',
 (SELECT count(*) FROM e0034_restore.violations('rh_a06b') WHERE kind='evidence_missing' AND reason LIKE 'journal_operation.%')=2);
SELECT rh_t.t_expect('R06c-absent-archive-schema-raises',$$SELECT * FROM e0034_restore.violations('rh_absent')$$,'3F000');

-- R07 a stamped enabled row with no authorization is a violation even with no current overlap; a disabled stamped row is history.
SELECT rh_t.mk0034('rh_a07');
SELECT rh_t.occ('rh_a07',1,rh_t.rid(1),rh_t.t_past(),60,true,1,gen_random_uuid());
SELECT rh_t.occ('rh_a07',2,rh_t.rid(2),rh_t.t_past()+interval '5 days',60,false,1,gen_random_uuid());
SELECT rh_t.t_assert('R07a-orphan-stamp-without-overlap-detected',
 rh_t.overlap_count('rh_a07')=0 AND rh_t.vcount('rh_a07','orphan_stamp','no_grant')=1 AND rh_t.vcount('rh_a07')=1);
SELECT rh_t.t_assert('R07b-disabled-stamped-row-not-reported',
 NOT EXISTS(SELECT FROM e0034_restore.violations('rh_a07') WHERE occurrence_a=2));

-- R08 independent golden vector for the canonical pair text and digest (recomputed here from a literal, not by the validator).
SELECT rh_t.mk0034('rh_g');
INSERT INTO rh_g.override_pair VALUES('00000000-0000-0000-0000-0000000000f1',1,rh_t.rid(1),'2026-01-01 00:00:00+00',10,1,11,1,
 '2026-01-01 00:30:00+00','2026-01-01 01:30:00+00');
SELECT rh_t.t_assert('R08-canonical-pair-digest-golden-vector',
 e0034_restore.pair_canon(1,rh_t.rid(1),'2026-01-01 00:00:00+00',10,1,11,1,'2026-01-01 00:30:00+00','2026-01-01 01:30:00+00')
  ='1|00000000-0000-0000-0000-000000000001|1767225600000000|10|1|11|1|1767227400000000|1767231000000000'
 AND e0034_restore.pair_set_digest('rh_g','00000000-0000-0000-0000-0000000000f1')=encode(sha256(convert_to(
  '1|00000000-0000-0000-0000-000000000001|1767225600000000|10|1|11|1|1767227400000000|1767231000000000','UTF8')),'hex'));
