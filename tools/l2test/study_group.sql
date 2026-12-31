-- A15 trial under L2's disposable administrator, in a force-rollback transaction.
-- The harness supplies the two received previews. A real approval must instead
-- load this snapshot from a group review bound to one journal operation.
CREATE FUNCTION pg_temp.apply_study_week(actor bigint, bot_id bigint, goal_id uuid,
                                         goal_version integer, previews jsonb, expected jsonb DEFAULT NULL)
RETURNS integer LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,pg_temp AS $$
DECLARE
 ep uuid;
 g adhyayan.goal;
 member jsonb;
 p beta.proposal;
 saved integer:=0;
 original jsonb;
 retire uuid;
 target uuid;
BEGIN
 PERFORM pg_advisory_xact_lock(18890421);
 IF current_setting('transaction_isolation')<>'read committed' OR
    jsonb_typeof(previews) IS DISTINCT FROM 'array' OR jsonb_array_length(previews) NOT BETWEEN 2 AND 7
 THEN RAISE EXCEPTION 'invalid group'; END IF;
 IF (SELECT count(DISTINCT (v->'rule'->>'request_id')::bigint) FROM jsonb_array_elements(previews) v)
    IS DISTINCT FROM jsonb_array_length(previews)::bigint
 THEN RAISE EXCEPTION 'duplicate or missing proposal request' USING ERRCODE='P1502'; END IF;
 SELECT a.epoch INTO STRICT ep FROM beta.authority a
 WHERE a.enabled AND a.recipient=actor AND a.bot=bot_id FOR SHARE;
 SELECT * INTO g FROM adhyayan.goal WHERE id=goal_id AND owner_scope=actor::text FOR UPDATE;
 IF NOT FOUND OR g.state<>'active' OR g.version IS DISTINCT FROM goal_version
 THEN RAISE EXCEPTION 'stale study goal' USING ERRCODE='P1501'; END IF;

 -- Lock and check the entire outgoing group, including individual-date changes. Even a pending single
 -- replacement can render a preview obsolete. The synthetic harness keeps the group revision in its caller.
 SELECT jsonb_agg(to_jsonb(x) ORDER BY x.id) INTO original FROM (
   SELECT r.id,r.revision,r.state,r.epoch,r.title,
     (SELECT jsonb_agg(to_jsonb(o) ORDER BY o.id) FROM beta.occurrence o WHERE o.rule=r.id) AS dates
   FROM beta.proposal r JOIN adhyayan.plan l ON l.proposal=r.id
   WHERE l.goal=g.id AND r.state IN ('active','paused','pending') ORDER BY r.id FOR UPDATE OF r
 ) x;
 IF original IS DISTINCT FROM expected OR
    (expected IS NOT NULL AND (jsonb_array_length(original)<>jsonb_array_length(previews)
     OR EXISTS(SELECT FROM jsonb_array_elements(original) v WHERE v->>'state'<>'active' OR (v->>'epoch')::uuid<>ep)))
 THEN RAISE EXCEPTION 'changed plan membership' USING ERRCODE='P1501'; END IF;

 IF original IS NOT NULL THEN
   -- A preview supplies a genuine synthetic transport request. There are no invented Telegram send receipts.
   -- The standard cancellation routine refuses an in-flight send and retains delivered slots and earlier sessions.
   FOR member IN SELECT value FROM jsonb_array_elements(original)
   LOOP
     target:=(member->>'id')::uuid;
     retire:=beta.review_change(actor,(previews->saved->'rule'->>'request_id')::bigint,target,'cancel');
     IF beta.apply_change(actor,retire) IS DISTINCT FROM 'cancelled'
     THEN RAISE EXCEPTION 'stale group change' USING ERRCODE='P1501'; END IF;
     saved:=saved+1;
   END LOOP;
   saved:=0;
 END IF;

 FOR member IN SELECT value FROM jsonb_array_elements(previews)
 LOOP
   SELECT r.* INTO p FROM beta.proposal r JOIN beta.ui_call c ON c.proposal=r.id
   WHERE r.id=(member->'rule'->>'id')::uuid AND r.epoch=ep AND r.state='pending'
     AND r.expires>clock_timestamp() AND to_jsonb(r)=member->'rule'
     AND r.title=g.title AND r.gregorian->>'unit'='week' AND r.gregorian->>'interval'='1'
     AND r.duration_minutes IS NOT NULL
     AND c.id=(member->>'call')::uuid AND c.epoch=ep AND c.chat=actor
     AND c.message=(member->>'message')::bigint AND c.method='sendMessage' AND c.state='received'
     AND NOT EXISTS(SELECT FROM beta.ui_change x WHERE x.proposal=r.id)
     AND NOT EXISTS(SELECT FROM beta.override_offer o WHERE o.proposal=r.id)
     AND NOT EXISTS(SELECT FROM adhyayan.plan l WHERE l.proposal=r.id)
   FOR UPDATE OF r,c;
   IF NOT FOUND OR (p.starts+p.at_time) AT TIME ZONE 'Asia/Kolkata'<=clock_timestamp()
   THEN RAISE EXCEPTION 'stale study preview' USING ERRCODE='P1502'; END IF;

   -- The ordinary materializer owns all occurrence, overlap and reminder checks.
   -- Any error (including a conflict on the last member) aborts this entire statement.
   IF beta.decide(actor,p.id,true) IS DISTINCT FROM 'active'
   THEN RAISE EXCEPTION 'study proposal expired' USING ERRCODE='P1502'; END IF;
   INSERT INTO adhyayan.plan(proposal,owner_scope,goal,allocator_version)
   VALUES(p.id,g.owner_scope,g.id,'civil.v1');
   saved:=saved+1;
 END LOOP;
 UPDATE adhyayan.goal SET version=version+1 WHERE id=g.id;
 RETURN saved;
END $$;
