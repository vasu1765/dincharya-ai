-- Optional M9 follow-up. Owner-provided checklists for existing routines only.
BEGIN;
DO $$ BEGIN
 IF current_database()<>'dincharya_personal_candidate' OR current_setting('server_version_num')::int/10000<>17
    OR to_regclass('beta.reflection_question') IS NULL OR to_regclass('beta.routine') IS NULL
 THEN RAISE EXCEPTION 'e0044 PG17 candidate required'; END IF;
END $$;
SELECT pg_advisory_xact_lock(18890421);
SET LOCAL ROLE personal_executor;

-- An empty list retains its version so an earlier Save cannot undo a later Clear.
CREATE TABLE beta.routine_step_list (
 routine uuid PRIMARY KEY REFERENCES beta.routine,
 revision integer NOT NULL CHECK(revision>0),
 items text[] NOT NULL CHECK(cardinality(items)<=8),
 changed timestamptz NOT NULL DEFAULT clock_timestamp()
);
REVOKE ALL ON beta.routine_step_list FROM PUBLIC;
GRANT SELECT ON beta.routine_step_list TO personal_backup;
CREATE TRIGGER journal_sync BEFORE INSERT OR UPDATE OR DELETE ON beta.routine_step_list
 FOR EACH STATEMENT EXECUTE FUNCTION beta.journal_force_sync();

CREATE FUNCTION beta.routine_steps(actor bigint,bot_id bigint,routine_arg uuid)
RETURNS TABLE(revision integer,items text[])
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
BEGIN
 RETURN QUERY SELECT coalesce(s.revision,0),coalesce(s.items,ARRAY[]::text[])
  FROM beta.ui_preferences(actor,bot_id,NULL) p JOIN beta.routine r ON r.owner_scope=actor::text
  LEFT JOIN beta.routine_step_list s ON s.routine=r.id
  WHERE r.id=routine_arg AND r.state='active' AND p.settings->'enabled_domains' ? 'arogya';
END $$;

CREATE FUNCTION beta.set_routine_steps(actor bigint,bot_id bigint,routine_arg uuid,expected integer,items_arg text[])
RETURNS boolean LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
BEGIN
 IF items_arg IS NULL OR cardinality(items_arg)>8 OR coalesce(array_ndims(items_arg),1)<>1
    OR EXISTS(SELECT FROM unnest(items_arg) AS t(step) WHERE step IS NULL OR length(trim(step)) NOT BETWEEN 1 AND 120 OR step ~ '[[:cntrl:]]')
 THEN RETURN false; END IF;
 PERFORM 1 FROM beta.routine r WHERE r.id=routine_arg AND r.owner_scope=actor::text AND r.state='active' FOR UPDATE;
 IF NOT FOUND OR NOT EXISTS(SELECT FROM beta.routine_steps(actor,bot_id,routine_arg) s WHERE s.revision=expected)
 THEN RETURN false; END IF;
 INSERT INTO beta.routine_step_list(routine,revision,items) VALUES(routine_arg,expected+1,items_arg)
 ON CONFLICT(routine) DO UPDATE SET items=excluded.items,revision=excluded.revision,changed=clock_timestamp();
 RETURN true;
END $$;

REVOKE ALL ON FUNCTION beta.routine_steps(bigint,bigint,uuid),beta.set_routine_steps(bigint,bigint,uuid,integer,text[]) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION beta.routine_steps(bigint,bigint,uuid),beta.set_routine_steps(bigint,bigint,uuid,integer,text[]) TO personal_gateway;
COMMIT;
