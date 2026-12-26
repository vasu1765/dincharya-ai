-- Adhyayan learning domain. Candidate-only, after the unchanged 56-migration chain.
-- Time, conflicts, approval and delivery stay in the existing calendar. This schema stores goals, topics, reports and
-- revision, and links a goal to the calendar proposal of its plan. Whether a plan is active is read from the calendar.
BEGIN;
DO $$ BEGIN
 IF current_database()<>'dincharya_personal_candidate' OR current_setting('server_version_num')::int / 10000<>17
    OR to_regclass('beta.gregorian_occurrence_edit') IS NULL
 THEN RAISE EXCEPTION 'e0037 PG17 candidate required'; END IF;
END $$;
SELECT pg_advisory_xact_lock(18890421);
CREATE SCHEMA adhyayan AUTHORIZATION personal_executor;
SET LOCAL ROLE personal_executor;

CREATE TABLE adhyayan.goal (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), owner_scope text NOT NULL CHECK(owner_scope ~ '^[A-Za-z0-9_-]{1,128}$'),
 title text NOT NULL CHECK(length(title) BETWEEN 1 AND 80),
 domain_tag text NOT NULL DEFAULT 'general' CHECK(domain_tag IN ('academic','career','language','spiritual','general')),
 skill_level text NOT NULL DEFAULT 'unspecified' CHECK(skill_level IN ('beginner','intermediate','advanced','unspecified')),
 target_date date CHECK(isfinite(target_date)), weekly_minutes integer CHECK(weekly_minutes BETWEEN 1 AND 10080),
 state text NOT NULL DEFAULT 'active' CHECK(state IN ('active','completed','archived')),
 version integer NOT NULL DEFAULT 1, created timestamptz NOT NULL DEFAULT now(), UNIQUE(id,owner_scope)
);
CREATE UNIQUE INDEX goal_title ON adhyayan.goal(owner_scope,lower(title)) WHERE state<>'archived';
CREATE TABLE adhyayan.topic (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), owner_scope text NOT NULL, goal uuid NOT NULL,
 title text NOT NULL CHECK(length(title) BETWEEN 1 AND 80), position integer NOT NULL CHECK(position>0),
 estimated_minutes integer CHECK(estimated_minutes>0),
 state text NOT NULL DEFAULT 'pending' CHECK(state IN ('pending','in_progress','done','skipped')),
 FOREIGN KEY(goal,owner_scope) REFERENCES adhyayan.goal(id,owner_scope), UNIQUE(goal,position), UNIQUE(id,goal,owner_scope)
);
CREATE UNIQUE INDEX topic_title ON adhyayan.topic(goal,lower(title));
CREATE TABLE adhyayan.resource (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), owner_scope text NOT NULL, goal uuid NOT NULL, topic uuid,
 kind text NOT NULL CHECK(kind IN ('link','book','note','video','other')), title text NOT NULL CHECK(length(title) BETWEEN 1 AND 200),
 locator text CHECK(length(locator)<=2000), user_note text CHECK(length(user_note)<=1000),
 FOREIGN KEY(goal,owner_scope) REFERENCES adhyayan.goal(id,owner_scope),
 FOREIGN KEY(topic,goal,owner_scope) REFERENCES adhyayan.topic(id,goal,owner_scope)
);
-- A plan is the link from a goal to a calendar proposal. A later replacement is followed through beta.ui_change.
CREATE TABLE adhyayan.plan (
 proposal uuid PRIMARY KEY REFERENCES beta.proposal, owner_scope text NOT NULL, goal uuid NOT NULL,
 allocator_version text NOT NULL, FOREIGN KEY(goal,owner_scope) REFERENCES adhyayan.goal(id,owner_scope)
);
-- The topic a reminder showed, fixed when the worker prepared it. Its buttons refer to this row.
CREATE TABLE adhyayan.session (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), owner_scope text NOT NULL, rule uuid NOT NULL REFERENCES beta.proposal,
 starts timestamptz NOT NULL, goal uuid NOT NULL, topic uuid NOT NULL, UNIQUE(rule,starts),
 FOREIGN KEY(topic,goal,owner_scope) REFERENCES adhyayan.topic(id,goal,owner_scope)
);
CREATE TABLE adhyayan.quiz_attempt (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), request bigint UNIQUE NOT NULL, owner_scope text NOT NULL,
 goal uuid NOT NULL, topic uuid NOT NULL, contract text NOT NULL, provider text NOT NULL CHECK(provider='mock'),
 items jsonb NOT NULL CHECK(jsonb_typeof(items)='array' AND jsonb_array_length(items) BETWEEN 1 AND 10),
 answers integer[] NOT NULL DEFAULT '{}' CHECK(cardinality(answers)<=jsonb_array_length(items)),
 created timestamptz NOT NULL DEFAULT now(), FOREIGN KEY(topic,goal,owner_scope) REFERENCES adhyayan.topic(id,goal,owner_scope)
);
CREATE TABLE adhyayan.model_usage (
 id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY, owner_scope text NOT NULL, request bigint NOT NULL,
 provider text NOT NULL CHECK(provider='mock'), contract text NOT NULL, input_digest text NOT NULL CHECK(input_digest ~ '^[0-9a-f]{64}$'),
 cost_micros bigint NOT NULL DEFAULT 0 CHECK(cost_micros=0), UNIQUE(request,contract)
);
CREATE TABLE adhyayan.review (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), epoch uuid NOT NULL, owner_scope text NOT NULL, request bigint UNIQUE NOT NULL,
 action text NOT NULL CHECK(action IN ('goal','topics','resource','report','change','topic')), body jsonb NOT NULL CHECK(octet_length(body::text)<=16384),
 goal uuid, goal_version integer, preview uuid UNIQUE NOT NULL REFERENCES beta.ui_call, expires timestamptz NOT NULL,
 outcome text CHECK(outcome IN ('applied','rejected','expired','stale')), CHECK((goal IS NULL)=(action='goal'))
);
CREATE TABLE adhyayan.progress_event (
 id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY, owner_scope text NOT NULL, review uuid UNIQUE NOT NULL REFERENCES adhyayan.review,
 goal uuid NOT NULL, topic uuid NOT NULL, session uuid UNIQUE REFERENCES adhyayan.session,
 attempt uuid UNIQUE REFERENCES adhyayan.quiz_attempt, kind text NOT NULL CHECK(kind IN ('done','partial','skipped','quiz_result')),
 minutes integer CHECK(minutes BETWEEN 0 AND 1440), score integer, out_of integer, day date NOT NULL, reported_at timestamptz NOT NULL DEFAULT now(),
 CHECK((score IS NULL)=(out_of IS NULL) AND (score IS NULL OR (out_of>0 AND score BETWEEN 0 AND out_of))),
 FOREIGN KEY(topic,goal,owner_scope) REFERENCES adhyayan.topic(id,goal,owner_scope)
);
CREATE TRIGGER progress_event_immutable BEFORE UPDATE OR DELETE OR TRUNCATE ON adhyayan.progress_event
 FOR EACH STATEMENT EXECUTE FUNCTION beta.lunar_immutable();
CREATE TABLE adhyayan.revision_item (
 topic uuid PRIMARY KEY, owner_scope text NOT NULL, goal uuid NOT NULL, algorithm text NOT NULL, box integer NOT NULL CHECK(box BETWEEN 1 AND 10),
 due date NOT NULL, last_result text NOT NULL, FOREIGN KEY(topic,goal,owner_scope) REFERENCES adhyayan.topic(id,goal,owner_scope)
);

-- The authenticated owner is the scope. It survives a restore, unlike the authority epoch, which only fences previews.
CREATE FUNCTION adhyayan.scope(actor bigint,bot_id bigint) RETURNS text
LANGUAGE plpgsql SET search_path=pg_catalog,pg_temp AS $$
BEGIN PERFORM beta.ui_owner(actor,bot_id); RETURN actor::text; END $$;

-- The goal of a calendar rule: linked directly, or a confirmed replacement (made by /plan or by /rules) of a linked rule.
CREATE FUNCTION adhyayan.goal_of(rule_arg uuid) RETURNS uuid
LANGUAGE sql STABLE SET search_path=pg_catalog,pg_temp AS $$
 WITH RECURSIVE line(id,depth) AS (SELECT rule_arg,0 UNION ALL
   SELECT c.target,line.depth+1 FROM line JOIN beta.ui_change c ON c.proposal=line.id AND c.action='replace')
 SELECT p.goal FROM line JOIN adhyayan.plan p ON p.proposal=line.id ORDER BY line.depth LIMIT 1
$$;

CREATE FUNCTION adhyayan.current_rule(goal_arg uuid) RETURNS uuid
LANGUAGE sql STABLE SET search_path=pg_catalog,pg_temp AS $$
 WITH RECURSIVE line(id) AS (SELECT p.proposal FROM adhyayan.plan p WHERE p.goal=goal_arg UNION
   SELECT c.proposal FROM line JOIN beta.ui_change c ON c.target=line.id AND c.action='replace')
 SELECT r.id FROM line JOIN beta.proposal r ON r.id=line.id JOIN beta.authority a ON a.epoch=r.epoch AND a.singleton
 WHERE r.state IN ('active','paused') AND adhyayan.goal_of(r.id)=goal_arg ORDER BY r.request_id DESC LIMIT 1
$$;

CREATE FUNCTION adhyayan.next_topic(goal_arg uuid) RETURNS uuid
LANGUAGE sql STABLE SET search_path=pg_catalog,pg_temp AS $$
 SELECT t.id FROM adhyayan.topic t WHERE t.goal=goal_arg AND t.state IN ('pending','in_progress') ORDER BY t.position LIMIT 1
$$;

-- Everything the owner's learning views need, in one read. One owner's data is small.
CREATE FUNCTION adhyayan.load(actor bigint,bot_id bigint) RETURNS jsonb
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE who text:=adhyayan.scope(actor,bot_id);
BEGIN
 RETURN (SELECT coalesce(jsonb_agg(jsonb_build_object('id',g.id,'title',g.title,'domain_tag',g.domain_tag,'skill_level',g.skill_level,
   'target_date',g.target_date,'weekly_minutes',g.weekly_minutes,'version',g.version,'state',g.state,
   'minutes',(SELECT coalesce(sum(e.minutes),0) FROM adhyayan.progress_event e WHERE e.goal=g.id),
   'topics',(SELECT coalesce(jsonb_agg(jsonb_build_object('id',t.id,'title',t.title,'position',t.position,'state',t.state,
       'box',i.box,'due',i.due,
       'score',(SELECT e.score||'/'||e.out_of FROM adhyayan.progress_event e WHERE e.topic=t.id AND e.score IS NOT NULL ORDER BY e.id DESC LIMIT 1)) ORDER BY t.position),'[]') FROM adhyayan.topic t LEFT JOIN adhyayan.revision_item i ON i.topic=t.id WHERE t.goal=g.id),
   'resources',(SELECT coalesce(jsonb_agg(jsonb_build_object('topic',r.topic,'kind',r.kind,'title',r.title,'locator',r.locator) ORDER BY r.title,r.id),'[]')
       FROM adhyayan.resource r WHERE r.goal=g.id),
   'plan',(SELECT jsonb_build_object('rule',p.id,'revision',p.revision,'state',p.state,'clock',to_char(p.at_time,'HH24:MI'),
       'duration',p.duration_minutes,'gregorian',p.gregorian,
       'next',(SELECT min(o.starts) FROM beta.occurrence o WHERE o.rule=p.id AND o.enabled AND o.starts>now()))
     FROM beta.proposal p WHERE p.id=adhyayan.current_rule(g.id))
   ) ORDER BY g.created,g.id),'[]') FROM adhyayan.goal g WHERE g.owner_scope=who);
END $$;

-- The newest reports, oldest history kept in the table.
CREATE FUNCTION adhyayan.history(actor bigint,bot_id bigint,goal_arg uuid,many integer) RETURNS jsonb
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE who text:=adhyayan.scope(actor,bot_id);
BEGIN
 RETURN (SELECT coalesce(jsonb_agg(to_jsonb(v) ORDER BY v.id DESC),'[]') FROM (SELECT e.id,e.day,e.kind,e.minutes,e.score,e.out_of,t.title AS topic,g.title AS goal
   FROM adhyayan.progress_event e JOIN adhyayan.topic t ON t.id=e.topic JOIN adhyayan.goal g ON g.id=e.goal
   WHERE e.owner_scope=who AND (goal_arg IS NULL OR e.goal=goal_arg) ORDER BY e.id DESC LIMIT least(many,100)) v);
END $$;

CREATE FUNCTION adhyayan.draft(actor bigint,bot_id bigint,req bigint,action_arg text,goal_arg uuid,version_arg integer,body_arg jsonb)
RETURNS TABLE(review uuid,ticket uuid) LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE who text:=adhyayan.scope(actor,bot_id); prior adhyayan.review; t uuid; new_id uuid;
BEGIN
 SELECT * INTO prior FROM adhyayan.review r WHERE r.request=req;
 IF FOUND THEN
   IF (prior.owner_scope,prior.action) IS DISTINCT FROM (who,action_arg) THEN RAISE EXCEPTION 'learning request mismatch'; END IF;
   RETURN QUERY SELECT prior.id,NULL::uuid; RETURN;
 END IF;
 IF goal_arg IS NOT NULL AND NOT EXISTS(SELECT FROM adhyayan.goal g WHERE g.id=goal_arg AND g.owner_scope=who) THEN RETURN; END IF;
 t:=beta.ui_reply(actor,bot_id,req);
 IF t IS NULL THEN RETURN; END IF;
 INSERT INTO adhyayan.review(epoch,owner_scope,request,action,body,goal,goal_version,preview,expires)
 VALUES(beta.ui_owner(actor,bot_id),who,req,action_arg,body_arg,goal_arg,version_arg,t,clock_timestamp()+interval '15 minutes')
 RETURNING id INTO new_id;
 RETURN QUERY SELECT new_id,t;
END $$;

CREATE FUNCTION adhyayan.decide(actor bigint,bot_id bigint,review_arg uuid,origin bigint,accept boolean)
RETURNS TABLE(outcome text,replay boolean,action text,goal uuid) LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE who text:=adhyayan.scope(actor,bot_id); r adhyayan.review; g adhyayan.goal; b jsonb; result text; topic_id uuid;
BEGIN
 PERFORM pg_advisory_xact_lock(18890421);
 SELECT * INTO r FROM adhyayan.review x WHERE x.id=review_arg AND x.owner_scope=who AND x.epoch=beta.ui_owner(actor,bot_id) FOR UPDATE;
 IF NOT FOUND OR accept IS NULL OR NOT EXISTS(SELECT FROM beta.ui_call u WHERE u.id=r.preview AND u.method='sendMessage'
    AND u.state='received' AND u.chat=actor AND u.message=origin) THEN RETURN; END IF;
 IF r.outcome IS NOT NULL THEN RETURN QUERY SELECT r.outcome,true,r.action,coalesce(r.goal,CASE WHEN r.outcome='applied' THEN r.id END); RETURN; END IF;
 b:=r.body;
 IF r.goal IS NOT NULL THEN SELECT * INTO STRICT g FROM adhyayan.goal x WHERE x.id=r.goal FOR UPDATE; END IF;
 result:=CASE WHEN r.expires<=clock_timestamp() THEN 'expired' WHEN NOT accept THEN 'rejected'
   WHEN r.goal IS NOT NULL AND g.version<>r.goal_version THEN 'stale'
   WHEN r.action='goal' AND EXISTS(SELECT FROM adhyayan.goal x WHERE x.owner_scope=who AND x.state<>'archived' AND lower(x.title)=lower(b->>'title'))
     THEN 'stale'
   WHEN b->>'state' IN ('completed','archived') AND EXISTS(SELECT FROM beta.proposal p WHERE p.id=adhyayan.current_rule(r.goal) AND p.state IN ('active','paused'))
     THEN 'stale'
   WHEN r.action='report' AND EXISTS(SELECT FROM adhyayan.progress_event e
     WHERE e.session=(b->>'session')::uuid OR e.attempt=(b->>'attempt')::uuid) THEN 'stale'
   ELSE 'applied' END;
 IF result='applied' THEN
  BEGIN
   IF r.action='goal' THEN
     INSERT INTO adhyayan.goal(id,owner_scope,title,domain_tag,skill_level,target_date,weekly_minutes)
     VALUES(r.id,who,b->>'title',coalesce(b->>'domain_tag','general'),coalesce(b->>'skill_level','unspecified'),
            (b->>'target_date')::date,(b->>'weekly_minutes')::integer);
   ELSIF r.action='topics' THEN
     INSERT INTO adhyayan.topic(owner_scope,goal,title,position)
     SELECT who,r.goal,v.title,v.n+(SELECT coalesce(max(t.position),0) FROM adhyayan.topic t WHERE t.goal=r.goal)
     FROM jsonb_array_elements_text(b->'titles') WITH ORDINALITY v(title,n);
   ELSIF r.action='resource' THEN
     INSERT INTO adhyayan.resource(owner_scope,goal,topic,kind,title,locator)
     VALUES(who,r.goal,(b->>'topic')::uuid,b->>'kind',b->>'title',b->>'locator');
   ELSIF r.action='change' THEN       -- only the fields present in the preview change
     UPDATE adhyayan.goal x SET state=CASE WHEN b?'state' THEN b->>'state' ELSE x.state END,
       title=CASE WHEN b?'title' THEN b->>'title' ELSE x.title END,
       skill_level=CASE WHEN b?'skill_level' THEN coalesce(b->>'skill_level','unspecified') ELSE x.skill_level END,
       target_date=CASE WHEN b?'target_date' THEN (b->>'target_date')::date ELSE x.target_date END,
       weekly_minutes=CASE WHEN b?'weekly_minutes' THEN (b->>'weekly_minutes')::integer ELSE x.weekly_minutes END WHERE x.id=r.goal;
     -- An open plan preview of a goal that ends here can no longer be confirmed.
     UPDATE beta.proposal p SET expires=clock_timestamp() FROM adhyayan.plan l WHERE b->>'state' IN ('completed','archived')
       AND l.goal=r.goal AND p.id=l.proposal AND p.state='pending' AND p.expires>clock_timestamp();
   ELSIF r.action='topic' THEN
     UPDATE adhyayan.topic t SET title=CASE WHEN b?'title' THEN b->>'title' ELSE t.title END,
       state=CASE WHEN b?'state' THEN b->>'state' ELSE t.state END WHERE t.id=(b->>'topic')::uuid AND t.goal=r.goal;
   ELSE
     topic_id:=(b->>'topic')::uuid;
     INSERT INTO adhyayan.progress_event(owner_scope,review,goal,topic,session,attempt,kind,minutes,score,out_of,day)
     VALUES(who,r.id,r.goal,topic_id,(b->>'session')::uuid,(b->>'attempt')::uuid,b->>'kind',(b->>'minutes')::integer,
            (b->>'score')::integer,(b->>'out_of')::integer,(b->>'day')::date);
     -- A later revision report never reopens a finished topic.
     UPDATE adhyayan.topic t SET state=CASE b->>'kind' WHEN 'done' THEN 'done' WHEN 'skipped' THEN 'skipped' ELSE 'in_progress' END
     WHERE t.id=topic_id AND t.state<>'done';
     IF jsonb_typeof(b->'revision')='object' THEN
       INSERT INTO adhyayan.revision_item(topic,owner_scope,goal,algorithm,box,due,last_result)
       VALUES(topic_id,who,r.goal,b->'revision'->>'algorithm',(b->'revision'->>'box')::integer,(b->'revision'->>'due')::date,b->>'kind')
       ON CONFLICT(topic) DO UPDATE SET algorithm=excluded.algorithm,box=excluded.box,due=excluded.due,last_result=excluded.last_result;
     END IF;
   END IF;
   IF r.goal IS NOT NULL THEN UPDATE adhyayan.goal x SET version=x.version+1 WHERE x.id=r.goal; END IF;
  EXCEPTION WHEN unique_violation THEN result:='stale';     -- the database may treat two titles as equal that Python does not
  END;
 END IF;
 UPDATE adhyayan.review x SET outcome=result WHERE x.id=r.id;
 RETURN QUERY SELECT result,false,r.action,coalesce(r.goal,CASE WHEN result='applied' THEN r.id END);
END $$;

-- Called in the same transaction that reserves the calendar preview. An older open preview for the goal is retired, so
-- two previews can never both become its plan.
CREATE FUNCTION adhyayan.link_plan(actor bigint,bot_id bigint,proposal_arg uuid,goal_arg uuid,version_arg text) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE who text:=adhyayan.scope(actor,bot_id);
BEGIN
 IF NOT EXISTS(SELECT FROM beta.proposal p WHERE p.id=proposal_arg AND p.epoch=beta.ui_owner(actor,bot_id) AND p.state='pending')
    OR NOT EXISTS(SELECT FROM adhyayan.goal g WHERE g.id=goal_arg AND g.owner_scope=who)
 THEN RAISE EXCEPTION 'unknown study plan'; END IF;
 UPDATE beta.proposal p SET expires=clock_timestamp() FROM adhyayan.plan l
 WHERE l.goal=goal_arg AND p.id=l.proposal AND p.state='pending' AND p.id<>proposal_arg AND p.expires>clock_timestamp();
 INSERT INTO adhyayan.plan(proposal,owner_scope,goal,allocator_version) VALUES(proposal_arg,who,goal_arg,version_arg);
END $$;

-- Worker: the topic to show with a study reminder. Every reminder of one session shows the same topic. No row means an ordinary reminder, which stays unchanged.
CREATE FUNCTION adhyayan.open_session(ep uuid,rule_arg uuid,starts_arg timestamptz) RETURNS TABLE(session uuid,topic text)
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE goal_id uuid; topic_id uuid;
BEGIN
 IF NOT beta.owned('personal_worker') THEN RAISE EXCEPTION 'worker fenced' USING ERRCODE='42501'; END IF;
 IF NOT EXISTS(SELECT FROM beta.proposal p JOIN beta.authority a ON a.epoch=p.epoch AND a.enabled WHERE p.id=rule_arg AND p.epoch=ep) THEN RETURN; END IF;
 goal_id:=adhyayan.goal_of(rule_arg);
 topic_id:=adhyayan.next_topic(goal_id);
 IF topic_id IS NOT NULL THEN
   INSERT INTO adhyayan.session(owner_scope,rule,starts,goal,topic)
   SELECT g.owner_scope,rule_arg,starts_arg,g.id,topic_id FROM adhyayan.goal g WHERE g.id=goal_id AND g.state='active' ON CONFLICT(rule,starts) DO NOTHING;
 END IF;
 RETURN QUERY SELECT s.id,t.title FROM adhyayan.session s JOIN adhyayan.topic t ON t.id=s.topic
 WHERE s.rule=rule_arg AND s.starts=starts_arg;
END $$;

CREATE FUNCTION adhyayan.session_info(actor bigint,bot_id bigint,session_arg uuid)
RETURNS TABLE(goal uuid,topic uuid,starts timestamptz,duration integer,reported boolean)
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE who text:=adhyayan.scope(actor,bot_id);
BEGIN
 RETURN QUERY SELECT s.goal,s.topic,s.starts,p.duration_minutes,EXISTS(SELECT FROM adhyayan.progress_event e WHERE e.session=s.id)
 FROM adhyayan.session s JOIN beta.proposal p ON p.id=s.rule WHERE s.id=session_arg AND s.owner_scope=who;
END $$;

CREATE FUNCTION adhyayan.start_quiz(actor bigint,bot_id bigint,req bigint,topic_arg uuid,contract_arg text,items_arg jsonb) RETURNS uuid
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE who text:=adhyayan.scope(actor,bot_id); found_id uuid;
BEGIN
 INSERT INTO adhyayan.quiz_attempt(request,owner_scope,goal,topic,contract,provider,items)
 SELECT req,who,t.goal,t.id,contract_arg,'mock',items_arg FROM adhyayan.topic t WHERE t.id=topic_arg AND t.owner_scope=who
 ON CONFLICT(request) DO NOTHING;
 SELECT q.id INTO found_id FROM adhyayan.quiz_attempt q WHERE q.request=req AND q.owner_scope=who;
 RETURN found_id;
END $$;

-- Answers are taken in order, once each. `accepted` is false for an old or repeated button; `decided` is true once the
-- result has been shown.
CREATE FUNCTION adhyayan.answer_quiz(actor bigint,bot_id bigint,attempt_arg uuid,number_arg integer,choice_arg integer)
RETURNS TABLE(goal uuid,topic uuid,items jsonb,answers integer[],accepted boolean,reported boolean,decided boolean)
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE who text:=adhyayan.scope(actor,bot_id); q adhyayan.quiz_attempt; ok boolean;
BEGIN
 SELECT * INTO q FROM adhyayan.quiz_attempt x WHERE x.id=attempt_arg AND x.owner_scope=who FOR UPDATE;
 IF NOT FOUND THEN RETURN; END IF;
 ok:=number_arg=cardinality(q.answers) AND number_arg<jsonb_array_length(q.items)
   AND choice_arg>=0 AND choice_arg<jsonb_array_length(q.items->number_arg->'choices');
 IF ok THEN
   UPDATE adhyayan.quiz_attempt x SET answers=x.answers||choice_arg WHERE x.id=q.id;
   q.answers:=q.answers||choice_arg;
 END IF;
 RETURN QUERY SELECT q.goal,q.topic,q.items,q.answers,coalesce(ok,false),EXISTS(SELECT FROM adhyayan.progress_event e WHERE e.attempt=q.id),
   EXISTS(SELECT FROM adhyayan.review r WHERE r.owner_scope=who AND r.action='report' AND r.body->>'attempt'=q.id::text);
END $$;

CREATE FUNCTION adhyayan.record_usage(actor bigint,bot_id bigint,req bigint,contract_arg text,digest_arg text) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
BEGIN
 INSERT INTO adhyayan.model_usage(owner_scope,request,provider,contract,input_digest)
 VALUES(adhyayan.scope(actor,bot_id),req,'mock',contract_arg,digest_arg) ON CONFLICT DO NOTHING;
END $$;

REVOKE ALL ON ALL FUNCTIONS IN SCHEMA adhyayan FROM PUBLIC;
GRANT USAGE ON SCHEMA adhyayan TO personal_gateway,personal_worker,personal_backup;
GRANT EXECUTE ON FUNCTION adhyayan.load(bigint,bigint),adhyayan.history(bigint,bigint,uuid,integer),adhyayan.draft(bigint,bigint,bigint,text,uuid,integer,jsonb),
 adhyayan.decide(bigint,bigint,uuid,bigint,boolean),adhyayan.link_plan(bigint,bigint,uuid,uuid,text),
 adhyayan.session_info(bigint,bigint,uuid),adhyayan.start_quiz(bigint,bigint,bigint,uuid,text,jsonb),
 adhyayan.answer_quiz(bigint,bigint,uuid,integer,integer),adhyayan.record_usage(bigint,bigint,bigint,text,text) TO personal_gateway;
GRANT EXECUTE ON FUNCTION adhyayan.open_session(uuid,uuid,timestamptz) TO personal_worker;
GRANT SELECT ON ALL TABLES IN SCHEMA adhyayan TO personal_backup;
GRANT SELECT ON ALL SEQUENCES IN SCHEMA adhyayan TO personal_backup;
COMMIT;
