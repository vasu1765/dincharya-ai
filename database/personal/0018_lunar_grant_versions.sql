-- Append-only reauthorization of expired, unpublished lunar grants.
BEGIN;
DO $$ BEGIN
 IF current_database()<>'dincharya_personal_candidate' OR current_setting('server_version_num')::int/10000<>17
 THEN RAISE EXCEPTION 'personal PG17 required'; END IF;
END $$;
SET LOCAL ROLE personal_executor;

ALTER TABLE beta.lunar_qualification_grant
 DROP CONSTRAINT lunar_qualification_grant_pkey,
 DROP CONSTRAINT lunar_qualification_grant_profile_digest_key,
 DROP CONSTRAINT lunar_qualification_grant_candidate_digest_key,
 ADD COLUMN authorization_version integer NOT NULL DEFAULT 1 CHECK(authorization_version>0),
 ADD COLUMN authorized_at timestamptz NOT NULL DEFAULT clock_timestamp() CHECK(isfinite(authorized_at));
ALTER TABLE beta.lunar_qualification_grant
 ALTER COLUMN authorization_version DROP DEFAULT,
 ALTER COLUMN authorized_at DROP DEFAULT,
 ADD PRIMARY KEY(qualification_digest,authorization_version),
 ADD UNIQUE(profile_digest,authorization_version),
 ADD UNIQUE(candidate_digest,authorization_version);

DROP FUNCTION beta.authorize_qualified_lunar(text,text,timestamptz);
CREATE FUNCTION beta.authorize_qualified_lunar(qualification text,expected_digest text,expires timestamptz)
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
 IF NOT beta.lunar_json_fields(q,ARRAY['version','evidence','candidate_sha256','inventory_sha256',
     'profile_sha256','engine_sha256','source_sha256'])
    OR q->'version' IS DISTINCT FROM '1'::jsonb OR q->>'evidence' IS DISTINCT FROM 'direct'
    OR q->>'engine_sha256' IS DISTINCT FROM '5e1942e08cd5578377ac8b081b0adaac7fe74cea7073d741221f9a4a1dd16077'
    OR EXISTS(SELECT FROM unnest(ARRAY['candidate_sha256','inventory_sha256','profile_sha256','source_sha256']) k
      WHERE jsonb_typeof(q->k) IS DISTINCT FROM 'string' OR (q->>k) !~ '^[0-9a-f]{64}$')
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

DROP FUNCTION beta.publish_qualified_lunar(text,text,text);
CREATE FUNCTION beta.publish_qualified_lunar(artifact_arg text,reviewed_digest text,
 qualification_digest_arg text,authorization_version_arg integer)
RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE q beta.lunar_qualification_grant; evidence jsonb; b jsonb; r jsonb; f jsonb; p beta.lunar_profile;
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
 OR NOT beta.lunar_json_fields(b->'provenance',ARRAY['coverage_sha256','kernel_sha256','dependency_sha256'])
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

REVOKE ALL ON FUNCTION beta.authorize_qualified_lunar(text,text,timestamptz),
 beta.publish_qualified_lunar(text,text,text,integer) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION beta.authorize_qualified_lunar(text,text,timestamptz) TO personal_lunar_reviewer;
GRANT EXECUTE ON FUNCTION beta.publish_qualified_lunar(text,text,text,integer) TO personal_lunar_publisher;
COMMIT;
