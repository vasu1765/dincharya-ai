-- A separate evidence class under the existing journal-bound grant and publisher roles.
BEGIN;
DO $$ BEGIN
 IF current_database()<>'dincharya_personal_candidate' OR current_setting('server_version_num')::int/10000<>17
 THEN RAISE EXCEPTION 'personal PG17 required'; END IF;
END $$;
SET LOCAL ROLE personal_executor;

CREATE FUNCTION beta.lunar_algorithm_contract(qualification jsonb) RETURNS jsonb
LANGUAGE plpgsql IMMUTABLE SET search_path=pg_catalog,pg_temp AS $$
DECLARE raw text:=qualification->>'algorithm_contract'; scope jsonb;
BEGIN
 IF raw IS NULL OR octet_length(raw)>7168 OR NOT (raw IS JSON OBJECT WITH UNIQUE KEYS)
 OR encode(sha256(convert_to(raw,'UTF8')),'hex') IS DISTINCT FROM qualification->>'source_sha256'
 THEN RAISE EXCEPTION 'algorithm contract digest or encoding mismatch'; END IF;
 scope:=raw::jsonb;
 IF NOT beta.lunar_json_fields(scope,ARRAY['version','kind','engine_sha256','kernel_sha256','dependency_sha256',
        'evidence_sha256','location','timezone','geography','sunrise_models','guard_seconds','publisher_seconds',
        'first','end','families'])
 OR scope->'version' IS DISTINCT FROM '1'::jsonb OR scope->>'kind' IS DISTINCT FROM 'algorithm'
 OR scope->>'engine_sha256' IS DISTINCT FROM qualification->>'engine_sha256'
 OR scope->>'kernel_sha256' IS DISTINCT FROM 'c1c7feeab882263fc493a9d5a5b2ddd71b54826cdf65d8d17a76126b260a49f2'
 OR scope->'dependency_sha256' IS DISTINCT FROM '{"certifi-2025.10.5-py3-none-any.whl":"0f212c2744a9bb6de0c56639a6f68afe01ecd92d91f14ae897c4fe7bbeeef0de","jplephem-2.23-py3-none-any.whl":"66110814810b0b30213bdd058a85a41bedbc030bb8a365c85088674fe02546cf","numpy-2.3.4-cp312-cp312-manylinux_2_27_x86_64.manylinux_2_28_x86_64.whl":"4121c5beb58a7f9e6dfdee612cb24f4df5cd4db6e8261d7f4d7450a997a65d6a","pyerfa-2.0.1.5-cp39-abi3-manylinux_2_17_x86_64.manylinux2014_x86_64.whl":"0e43c7194e3242083f2350b46c09fd4bf8ba1bcc0ebd1460b98fc47fe2389906","sgp4-2.25-cp312-cp312-manylinux_2_5_x86_64.manylinux1_x86_64.manylinux_2_17_x86_64.manylinux2014_x86_64.whl":"911460477f1c52dcda2b3eb20538435b89b0a43668bcb5edd1e7700b7a1a0225","skyfield-1.55-py3-none-any.whl":"9f98964855067460c94aa81a337194136f4a97a62ba8bbbfac1b8556f2b66ad4"}'::jsonb
 OR scope->>'location' IS DISTINCT FROM 'delhi' OR scope->>'timezone' IS DISTINCT FROM 'Asia/Kolkata'
 OR scope->'geography' IS DISTINCT FROM '[286139,772090]'::jsonb
 OR scope->'sunrise_models' IS DISTINCT FROM '["upper_limb_50","pac_47_hypothesis"]'::jsonb
 OR scope->'guard_seconds' IS DISTINCT FROM '300'::jsonb OR scope->'publisher_seconds' IS DISTINCT FROM '90'::jsonb
 OR jsonb_typeof(scope->'evidence_sha256') IS DISTINCT FROM 'object'
 OR jsonb_typeof(scope->'families') IS DISTINCT FROM 'array'
 OR jsonb_typeof(scope->'first') IS DISTINCT FROM 'string'
 OR jsonb_typeof(scope->'end') IS DISTINCT FROM 'string'
 OR (scope->>'first') !~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}$' OR (scope->>'end') !~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}$'
 THEN RAISE EXCEPTION 'unreviewed algorithm contract'; END IF;
 IF (scope->>'first')::date<date '1901-01-01' OR (scope->>'end')::date>date '2100-01-01'
 OR (scope->>'first')::date>=(scope->>'end')::date
 OR (SELECT count(*) FROM jsonb_each(scope->'evidence_sha256')) NOT BETWEEN 1 AND 12
 OR EXISTS (SELECT FROM jsonb_each(scope->'evidence_sha256') e
       WHERE e.key !~ '^[a-z][a-z0-9_-]{0,47}$' OR jsonb_typeof(e.value)<>'string' OR (e.value#>>'{}') !~ '^[0-9a-f]{64}$')
 OR jsonb_array_length(scope->'families') NOT BETWEEN 1 AND 12
 OR EXISTS (SELECT FROM jsonb_array_elements(scope->'families') f
       WHERE NOT beta.lunar_json_fields(f,ARRAY['frequency','convention','intercalation'])
          OR NOT COALESCE(f->>'frequency' IN ('monthly','annual') AND f->>'convention' IN ('amanta','purnimanta')
                    AND f->>'intercalation' IN ('ordinary','adhika','both'),false))
 OR (SELECT count(DISTINCT f) FROM jsonb_array_elements(scope->'families') f)<>jsonb_array_length(scope->'families')
 THEN RAISE EXCEPTION 'invalid bounded algorithm families or evidence'; END IF;
 RETURN scope;
END $$;
REVOKE ALL ON FUNCTION beta.lunar_algorithm_contract(jsonb) FROM PUBLIC;

CREATE OR REPLACE FUNCTION beta.authorize_qualified_lunar_unbound(qualification text,expected_digest text,expires timestamptz)
RETURNS integer LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE q jsonb; cutoff timestamptz:=clock_timestamp(); latest beta.lunar_qualification_grant; version integer;
BEGIN
 IF session_user<>'personal_lunar_reviewer' THEN
  RAISE EXCEPTION 'lunar reviewer required' USING ERRCODE='42501';
 END IF;
 IF qualification IS NULL OR octet_length(qualification)>8192
    OR NOT (qualification IS JSON OBJECT WITH UNIQUE KEYS)
    OR expected_digest IS DISTINCT FROM encode(sha256(convert_to(qualification,'UTF8')),'hex')
    OR expires IS NULL OR expires<=cutoff OR expires>cutoff+interval '24 hours'
 THEN RAISE EXCEPTION 'invalid lunar qualification or authorization window'; END IF;
 q:=qualification::jsonb;
 IF q->'version' IS DISTINCT FROM '1'::jsonb
    OR q->>'engine_sha256' IS DISTINCT FROM '5e1942e08cd5578377ac8b081b0adaac7fe74cea7073d741221f9a4a1dd16077'
    OR EXISTS(SELECT FROM unnest(ARRAY['candidate_sha256','profile_sha256','source_sha256']) k
      WHERE jsonb_typeof(q->k) IS DISTINCT FROM 'string' OR (q->>k) !~ '^[0-9a-f]{64}$')
 THEN RAISE EXCEPTION 'invalid lunar qualification pins'; END IF;
 IF q->>'evidence' = 'algorithm' THEN
   IF NOT beta.lunar_json_fields(q,ARRAY['version','evidence','candidate_sha256','algorithm_contract',
      'profile_sha256','engine_sha256','source_sha256']) THEN RAISE EXCEPTION 'invalid algorithm qualification'; END IF;
   PERFORM beta.lunar_algorithm_contract(q);
 ELSIF q->>'evidence' IS DISTINCT FROM 'direct'
    OR NOT beta.lunar_json_fields(q,ARRAY['version','evidence','candidate_sha256','inventory_sha256',
       'profile_sha256','engine_sha256','source_sha256'])
    OR jsonb_typeof(q->'inventory_sha256') IS DISTINCT FROM 'string' OR (q->>'inventory_sha256') !~ '^[0-9a-f]{64}$'
 THEN RAISE EXCEPTION 'invalid direct lunar qualification'; END IF;
 PERFORM pg_advisory_xact_lock(18890421);
 cutoff:=clock_timestamp();
 IF expires<=cutoff THEN
  RAISE EXCEPTION 'lunar authorization expired while waiting for publication lock';
 END IF;
 IF EXISTS(SELECT FROM beta.lunar_profile WHERE digest=q->>'profile_sha256') THEN
  RAISE EXCEPTION 'published or withdrawn lunar profile cannot be reauthorized';
 END IF;
 SELECT * INTO latest FROM beta.lunar_qualification_grant
  WHERE profile_digest=q->>'profile_sha256' ORDER BY authorization_version DESC LIMIT 1;
 IF FOUND THEN
  IF latest.qualification_digest<>expected_digest OR latest.candidate_digest<>q->>'candidate_sha256' THEN
   RAISE EXCEPTION 'exact reviewed bytes required for lunar reauthorization';
  END IF;
  IF latest.expires_at>cutoff THEN
   RAISE EXCEPTION 'current lunar authorization is still valid';
  END IF;
  version:=latest.authorization_version+1;
 ELSE
  version:=1;
 END IF;
 INSERT INTO beta.lunar_qualification_grant(qualification_digest,profile_digest,candidate_digest,artifact,
        expires_at,authorization_version,authorized_at)
 VALUES(expected_digest,q->>'profile_sha256',q->>'candidate_sha256',qualification,expires,version,cutoff);
 RETURN version;
END $$;

CREATE OR REPLACE FUNCTION beta.publish_qualified_lunar_unbound(artifact_arg text,reviewed_digest text,
 qualification_digest_arg text,authorization_version_arg integer)
RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE q beta.lunar_qualification_grant; evidence jsonb; b jsonb; r jsonb; f jsonb; p beta.lunar_profile;
 algorithm jsonb;
 anchor_day date; chosen date; margin integer;
 months constant text[]:=ARRAY['chaitra','vaishakha','jyeshtha','ashadha','shravana','bhadrapada',
    'ashvina','kartika','margashirsha','pausha','magha','phalguna'];
BEGIN
 IF session_user<>'personal_lunar_publisher' THEN RAISE EXCEPTION 'publisher required' USING ERRCODE='42501'; END IF;
 IF artifact_arg IS NULL OR octet_length(artifact_arg)>65536
 OR NOT (artifact_arg IS JSON OBJECT WITH UNIQUE KEYS)
 OR reviewed_digest IS DISTINCT FROM encode(sha256(convert_to(artifact_arg,'UTF8')),'hex')
 THEN RAISE EXCEPTION 'lunar artifact digest or encoding mismatch'; END IF;
 PERFORM pg_advisory_xact_lock(18890421);
 SELECT * INTO q FROM beta.lunar_qualification_grant
 WHERE qualification_digest=qualification_digest_arg AND authorization_version=authorization_version_arg
 AND profile_digest=reviewed_digest;
 IF NOT FOUND OR q.expires_at<=clock_timestamp() OR EXISTS(
    SELECT FROM beta.lunar_qualification_grant n WHERE n.profile_digest=reviewed_digest
    AND n.authorization_version>q.authorization_version) THEN
  RAISE EXCEPTION 'current exact lunar publication authorization required' USING ERRCODE='42501';
 END IF;
 IF EXISTS(SELECT FROM beta.lunar_profile WHERE digest=reviewed_digest) THEN
  RAISE EXCEPTION 'lunar publication replay or withdrawn profile';
 END IF;
 evidence:=q.artifact::jsonb;
 b:=artifact_arg::jsonb;
 r:=b->'rule';
 IF NOT beta.lunar_json_fields(b,ARRAY['version','scope','engine_sha256','source_sha256','location',
    'timezone','guard_seconds','publisher_seconds','sunrise_models','first','end','rule','forecasts','provenance'])
 OR b->'version' IS DISTINCT FROM '1'::jsonb OR b->>'scope' IS DISTINCT FROM 'qualified'
 OR b->>'engine_sha256' IS DISTINCT FROM '5e1942e08cd5578377ac8b081b0adaac7fe74cea7073d741221f9a4a1dd16077'
 OR b->>'source_sha256' IS DISTINCT FROM evidence->>'source_sha256'
 OR b->>'engine_sha256' IS DISTINCT FROM evidence->>'engine_sha256'
 OR b->'provenance'->>'kernel_sha256' IS DISTINCT FROM 'c1c7feeab882263fc493a9d5a5b2ddd71b54826cdf65d8d17a76126b260a49f2'
 OR jsonb_typeof(b->'provenance'->'coverage_sha256') IS DISTINCT FROM 'string'
 OR (b->'provenance'->>'coverage_sha256') !~ '^[0-9a-f]{64}$'
 OR jsonb_typeof(b->'provenance'->'dependency_sha256') IS DISTINCT FROM 'object'
 OR b->>'location' IS DISTINCT FROM 'delhi' OR b->>'timezone' IS DISTINCT FROM 'Asia/Kolkata'
 OR b->'guard_seconds' IS DISTINCT FROM '300'::jsonb OR b->'publisher_seconds' IS DISTINCT FROM '90'::jsonb
 OR b->'sunrise_models' IS DISTINCT FROM '["upper_limb_50","pac_47_hypothesis"]'::jsonb
 OR NOT beta.lunar_json_fields(r,ARRAY['frequency','ordinal','month','convention','intercalation','repeated','birth_basis'])
 OR jsonb_typeof(r->'ordinal') IS DISTINCT FROM 'number' OR (r->>'ordinal') !~ '^[0-9]{1,2}$'
 OR (r->>'month' IS NOT NULL AND (r->>'month')<>ALL(months))
 OR jsonb_typeof(b->'forecasts') IS DISTINCT FROM 'array'
 OR (b->>'first') !~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}$' OR (b->>'end') !~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}$'
 THEN RAISE EXCEPTION 'unreviewed lunar profile'; END IF;
 IF evidence->>'evidence'='algorithm' THEN
   algorithm:=beta.lunar_algorithm_contract(evidence);
   IF NOT beta.lunar_json_fields(b->'provenance',ARRAY['kind','coverage_sha256','kernel_sha256','dependency_sha256'])
      OR b->'provenance'->>'kind' IS DISTINCT FROM 'algorithm'
      OR b->'provenance'->>'coverage_sha256' IS DISTINCT FROM evidence->>'source_sha256'
      OR b->'provenance'->'dependency_sha256' IS DISTINCT FROM algorithm->'dependency_sha256'
      OR (b->>'first')::date<(algorithm->>'first')::date OR (b->>'end')::date>(algorithm->>'end')::date
      OR NOT EXISTS(SELECT FROM jsonb_array_elements(algorithm->'families') family
           WHERE family = jsonb_build_object('frequency',r->'frequency','convention',r->'convention',
                 'intercalation',r->'intercalation'))
   THEN RAISE EXCEPTION 'profile exceeds reviewed algorithm scope'; END IF;
 ELSIF NOT beta.lunar_json_fields(b->'provenance',ARRAY['coverage_sha256','kernel_sha256','dependency_sha256'])
 THEN RAISE EXCEPTION 'invalid direct lunar provenance'; END IF;
 IF jsonb_array_length(b->'forecasts') NOT BETWEEN 1 AND 64 THEN
  RAISE EXCEPTION 'invalid lunar forecast count';
 END IF;
 IF (b->>'end')::date<=(clock_timestamp() AT TIME ZONE 'Asia/Kolkata')::date
    OR (b->>'end')::date-(b->>'first')::date>366
    OR NOT EXISTS(SELECT FROM jsonb_array_elements(b->'forecasts') row
      WHERE (row->>'day')::date>=(clock_timestamp() AT TIME ZONE 'Asia/Kolkata')::date)
 THEN RAISE EXCEPTION 'expired window or no remaining lunar coverage'; END IF;
 INSERT INTO beta.lunar_profile(digest,artifact,first_day,end_day,frequency,ordinal,month,convention,
       intercalation,repeated,birth_basis)
 VALUES(reviewed_digest,artifact_arg,(b->>'first')::date,(b->>'end')::date,
    r->>'frequency',(r->>'ordinal')::integer,r->>'month',r->>'convention',
    r->>'intercalation',r->>'repeated',r->>'birth_basis') RETURNING * INTO p;
 FOR f IN SELECT value FROM jsonb_array_elements(b->'forecasts') LOOP
   IF NOT beta.lunar_json_fields(f,ARRAY['cycle','month','intercalation','anchor','status','day','margin_seconds'])
   OR jsonb_typeof(f->'cycle') IS DISTINCT FROM 'number' OR (f->>'cycle') !~ '^-?[0-9]{1,4}$'
   OR f->>'month' IS NULL OR (f->>'month')<>ALL(months)
   OR (p.month IS NOT NULL AND f->>'month'<>p.month)
   OR f->>'intercalation' IS NULL OR f->>'intercalation' NOT IN ('ordinary','adhika')
   OR (p.intercalation<>'both' AND f->>'intercalation'<>p.intercalation)
   OR (f->>'anchor') !~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}$'
   OR (f->>'day' IS NOT NULL AND (f->>'day') !~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}$')
   OR (f->>'margin_seconds' IS NOT NULL AND
       (jsonb_typeof(f->'margin_seconds')<>'number' OR (f->>'margin_seconds') !~ '^[0-9]{1,6}$'))
   OR (f->>'status'='repeated_selected' AND p.repeated='review')
   THEN RAISE EXCEPTION 'unadmitted lunar forecast'; END IF;
   anchor_day:=(f->>'anchor')::date;
   chosen:=(f->>'day')::date;
   margin:=(f->>'margin_seconds')::integer;
   IF NOT (anchor_day>=p.first_day AND anchor_day<p.end_day) THEN
     RAISE EXCEPTION 'forecast outside reviewed horizon';
   END IF;
   INSERT INTO beta.lunar_forecast VALUES(p.digest,
      jsonb_build_object('version',2,'convention',p.convention,'month',f->>'month',
        'intercalation',f->>'intercalation','lunation_cycle',(f->>'cycle')::integer,
        'paksha',CASE WHEN p.ordinal<=15 THEN 'shukla' ELSE 'krishna' END,
        'tithi',(p.ordinal-1)%15+1),
      (f->>'cycle')::integer,anchor_day,chosen,f->>'status',margin);
 END LOOP;
END $$;

CREATE FUNCTION beta.ui_lunar_preview_source(actor bigint,bot_id bigint,proposal_arg uuid) RETURNS text
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE source_count integer; source_kind text;
BEGIN
 PERFORM beta.ui_owner(actor,bot_id);
 SELECT count(DISTINCT kind),min(kind) INTO source_count,source_kind FROM (
   SELECT CASE WHEN p.artifact::jsonb->'provenance'->>'kind'='algorithm' THEN 'algorithm'
               WHEN p.artifact::jsonb->>'scope'='qualified' THEN 'direct' ELSE 'synthetic' END AS kind
   FROM beta.lunar_rule_member m JOIN beta.lunar_profile p ON p.digest=m.profile
   JOIN beta.proposal prop ON prop.id=m.rule JOIN beta.authority a ON a.epoch=prop.epoch
   WHERE m.rule=proposal_arg AND a.enabled
 ) sources;
 IF source_count<>1 THEN RAISE EXCEPTION 'missing or mixed lunar preview provenance'; END IF;
 RETURN source_kind;
END $$;
REVOKE ALL ON FUNCTION beta.ui_lunar_preview_source(bigint,bigint,uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION beta.ui_lunar_preview_source(bigint,bigint,uuid) TO personal_gateway;

-- Retain the preexisting ACLs of both internal functions. The journal entry points
-- in 0019 and 0020 are still the only reviewer and publisher entry points.
COMMIT;
