-- A15 trial under L2's disposable administrator, in a force-rollback transaction.
-- The harness supplies the two received previews. A real approval must instead
-- load this snapshot from a group review bound to one journal operation.
CREATE FUNCTION pg_temp.apply_study_week(actor bigint, bot_id bigint, goal_id uuid,
                                         goal_version integer, previews jsonb)
RETURNS integer LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,pg_temp AS $$
DECLARE
 ep uuid;
 g adhyayan.goal;
 member jsonb;
 p beta.proposal;
 saved integer:=0;
BEGIN
 PERFORM pg_advisory_xact_lock(18890421);
 IF current_setting('transaction_isolation')<>'read committed' OR
    jsonb_typeof(previews) IS DISTINCT FROM 'array' OR jsonb_array_length(previews) NOT BETWEEN 2 AND 7
 THEN RAISE EXCEPTION 'invalid group'; END IF;
 SELECT a.epoch INTO STRICT ep FROM beta.authority a
 WHERE a.enabled AND a.recipient=actor AND a.bot=bot_id FOR SHARE;
 SELECT * INTO g FROM adhyayan.goal WHERE id=goal_id AND owner_scope=actor::text FOR UPDATE;
 -- Creation only. Even a pending single-rule draft could otherwise take over the goal later.
 IF NOT FOUND OR g.state<>'active' OR g.version IS DISTINCT FROM goal_version
    OR EXISTS(SELECT FROM adhyayan.plan l WHERE l.goal=g.id)
 THEN RAISE EXCEPTION 'stale study goal' USING ERRCODE='P1501'; END IF;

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
