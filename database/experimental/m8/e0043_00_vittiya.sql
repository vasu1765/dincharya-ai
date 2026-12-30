-- Bills and what the owner reports having paid. No money moves and no reminder comes from these tables.
-- Design: docs/engineering/M8-VITTIYA.md. Three empty tables and a replacement preference validator.
BEGIN;
DO $$ BEGIN
 IF current_database()<>'dincharya_personal_candidate' OR current_setting('server_version_num')::int/10000<>17
    OR to_regprocedure('beta.routine_days(bigint,bigint,date,date)') IS NULL
 THEN RAISE EXCEPTION 'e0042 PG17 candidate required'; END IF;
END $$;
SELECT pg_advisory_xact_lock(18890421);
SET LOCAL ROLE personal_executor;

CREATE TABLE beta.bill (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
 owner_scope text NOT NULL,
 name text NOT NULL CHECK(length(name) BETWEEN 1 AND 40),
 state text NOT NULL DEFAULT 'active' CHECK(state IN ('active','stopped')),
 created timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE UNIQUE INDEX bill_name ON beta.bill(owner_scope,lower(name));
CREATE TABLE beta.bill_schedule (
 rule uuid PRIMARY KEY REFERENCES beta.proposal,
 bill uuid NOT NULL REFERENCES beta.bill,
 first_due date NOT NULL CHECK(isfinite(first_due)),
 linked timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE TABLE beta.bill_payment (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
 owner_scope text NOT NULL,
 bill uuid NOT NULL REFERENCES beta.bill,
 occurrence bigint NOT NULL REFERENCES beta.occurrence,
 request bigint NOT NULL CHECK(request>0),
 paid_on date NOT NULL CHECK(isfinite(paid_on)),
 amount_paise bigint NOT NULL CHECK(amount_paise BETWEEN 0 AND 1000000000),
 said_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 removed_at timestamptz,
 UNIQUE(owner_scope,request)
);
CREATE UNIQUE INDEX bill_paid_once ON beta.bill_payment(occurrence) WHERE removed_at IS NULL;
REVOKE ALL ON beta.bill,beta.bill_schedule,beta.bill_payment FROM PUBLIC;
GRANT SELECT ON beta.bill,beta.bill_schedule,beta.bill_payment TO personal_backup;

CREATE FUNCTION beta.bills(actor bigint,bot_id bigint) RETURNS TABLE(id uuid,name text,rules uuid[])
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
BEGIN
 PERFORM beta.ui_owner(actor,bot_id);
 RETURN QUERY SELECT b.id,b.name,ARRAY(SELECT DISTINCT v FROM beta.bill_schedule s CROSS JOIN beta.rule_versions(s.rule) v WHERE s.bill=b.id)
  FROM beta.bill b WHERE b.owner_scope=actor::text AND b.state='active' ORDER BY b.created,b.id;
END $$;

-- Preview dates are derived from the same occurrences that drive reminders, including lunar and one-time schedules.
CREATE FUNCTION beta.bill_dates(actor bigint,bot_id bigint,rule_arg uuid) RETURNS TABLE(day date)
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE ep uuid;
BEGIN
 ep:=beta.ui_owner(actor,bot_id);
 RETURN QUERY SELECT DISTINCT (o.starts AT TIME ZONE 'Asia/Kolkata')::date
  FROM beta.occurrence o JOIN beta.proposal p ON p.id=o.rule
  WHERE p.id=rule_arg AND p.epoch=ep AND p.state='active' AND o.enabled
   AND (o.starts AT TIME ZONE 'Asia/Kolkata')::date >= (now() AT TIME ZONE 'Asia/Kolkata')::date-31
  ORDER BY 1;
END $$;

-- Re-link after cancellation or restore, keeping history. An active or paused schedule can be changed in /rules.
CREATE FUNCTION beta.save_bill(actor bigint,bot_id bigint,name_arg text,rule_arg uuid,first_arg date) RETURNS text
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE ep uuid; b beta.bill; other uuid;
BEGIN
 PERFORM pg_advisory_xact_lock(18890421);
 ep:=beta.ui_owner(actor,bot_id);
 SELECT * INTO b FROM beta.bill x WHERE x.owner_scope=actor::text AND lower(x.name)=lower(name_arg);
 IF b.state IS DISTINCT FROM 'active' AND (SELECT count(*) FROM beta.bill x WHERE x.owner_scope=actor::text AND x.state='active')>=20
 THEN RETURN 'full'; END IF;
 IF NOT EXISTS(SELECT FROM beta.bill_dates(actor,bot_id,rule_arg) d WHERE d.day=first_arg) THEN RETURN 'gone'; END IF;
 IF adhyayan.goal_of(rule_arg) IS NOT NULL THEN RETURN 'study'; END IF;
 SELECT s.bill INTO other FROM beta.bill_schedule s WHERE s.rule IN (SELECT beta.rule_versions(rule_arg));
 IF FOUND AND other IS DISTINCT FROM b.id THEN RETURN 'taken'; END IF;
 IF b.state='active' AND EXISTS(
    SELECT FROM beta.bill_schedule s CROSS JOIN beta.rule_versions(s.rule) v JOIN beta.proposal p ON p.id=v
    WHERE s.bill=b.id AND p.epoch=ep AND p.state IN ('active','paused')
 ) THEN RETURN 'active'; END IF;
 IF b.id IS NULL THEN
   INSERT INTO beta.bill(owner_scope,name) VALUES(actor::text,name_arg) RETURNING * INTO b;
 ELSE
   UPDATE beta.bill SET state='active' WHERE id=b.id;
 END IF;
 IF other IS NULL THEN
   INSERT INTO beta.bill_schedule(rule,bill,first_due) VALUES(rule_arg,b.id,first_arg);
 ELSE
   UPDATE beta.bill_schedule SET first_due=least(first_due,first_arg),linked=clock_timestamp()
    WHERE bill=b.id AND rule IN (SELECT beta.rule_versions(rule_arg));
 END IF;
 RETURN 'saved';
END $$;

CREATE FUNCTION beta.stop_bill(actor bigint,bot_id bigint,bill_arg uuid) RETURNS boolean
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
BEGIN
 PERFORM pg_advisory_xact_lock(18890421);
 PERFORM beta.ui_owner(actor,bot_id);
 UPDATE beta.bill SET state='stopped' WHERE id=bill_arg AND owner_scope=actor::text;
 RETURN FOUND;
END $$;

-- A move carries an early payment with it, even across first_due. Replacing a schedule gives it fresh occurrences.
-- A skip, cancellation or pause disables dates. Already stated amounts still count in the year paid.
CREATE FUNCTION beta.bill_dues(actor bigint,bot_id bigint,last date)
RETURNS TABLE(bill uuid,occurrence bigint,starts timestamptz,payment uuid,title text)
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE ep uuid;
BEGIN
 ep:=beta.ui_owner(actor,bot_id);
 RETURN QUERY
 SELECT b.id,base.id,o.starts,p.id,r.title FROM beta.bill b JOIN beta.bill_schedule s ON s.bill=b.id
 CROSS JOIN beta.rule_versions(s.rule) v JOIN beta.proposal r ON r.id=v JOIN beta.occurrence o ON o.rule=r.id
 LEFT JOIN beta.gregorian_occurrence_edit e ON e.replacement=o.id
 JOIN beta.occurrence base ON base.id=coalesce(e.original,o.id)
 LEFT JOIN beta.bill_payment p ON p.occurrence=base.id AND p.removed_at IS NULL
 WHERE b.owner_scope=actor::text AND b.state='active' AND o.enabled
   AND (r.epoch=ep OR o.starts<=now())
   AND greatest(o.starts,base.starts)>=s.first_due::timestamp AT TIME ZONE 'Asia/Kolkata'
   AND o.starts<(last+1)::timestamp AT TIME ZONE 'Asia/Kolkata'
 ORDER BY o.starts,o.id;
END $$;

-- One live payment per original occurrence. The request id also handles a Telegram retry after a crash or Undo.
CREATE FUNCTION beta.pay_bill(actor bigint,bot_id bigint,request_arg bigint,bill_arg uuid,occurrence_arg bigint,day_arg date,paise_arg bigint,expected_arg timestamptz DEFAULT NULL)
RETURNS uuid LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE saved uuid;
BEGIN
 PERFORM pg_advisory_xact_lock(18890421);
 PERFORM beta.ui_owner(actor,bot_id);
 -- A retry only represents the original, still-live payment. Never attach an old Undo id to a different receipt.
 SELECT p.id INTO saved FROM beta.bill_payment p WHERE p.owner_scope=actor::text AND p.request=request_arg
  AND p.bill=bill_arg AND p.occurrence=occurrence_arg AND p.paid_on=day_arg AND p.amount_paise=paise_arg AND p.removed_at IS NULL
  AND (expected_arg IS NULL OR EXISTS (SELECT FROM beta.bill_dues(actor,bot_id,'infinity'::date) d
                                      WHERE d.payment=p.id AND d.starts=expected_arg));
 IF FOUND THEN RETURN saved; END IF;
 INSERT INTO beta.bill_payment(owner_scope,bill,occurrence,request,paid_on,amount_paise)
  SELECT actor::text,bill_arg,occurrence_arg,request_arg,day_arg,paise_arg
  FROM beta.bill_dues(actor,bot_id,'infinity'::date) d
  WHERE d.bill=bill_arg AND d.occurrence=occurrence_arg AND d.payment IS NULL
   AND (expected_arg IS NULL OR d.starts=expected_arg)
  ON CONFLICT DO NOTHING RETURNING id INTO saved;
 RETURN saved;
END $$;

-- Use the final move even after a later skip, when the due date no longer appears in bill_dues.
CREATE FUNCTION beta.undo_bill_payment(actor bigint,bot_id bigint,payment_arg uuid)
RETURNS TABLE(name text,due date,amount_paise bigint)
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
BEGIN
 PERFORM pg_advisory_xact_lock(18890421);
 PERFORM beta.ui_owner(actor,bot_id);
 UPDATE beta.bill_payment x SET removed_at=clock_timestamp() WHERE x.id=payment_arg AND x.owner_scope=actor::text AND x.removed_at IS NULL;
 RETURN QUERY SELECT b.name,(o.starts AT TIME ZONE 'Asia/Kolkata')::date,p.amount_paise
 FROM beta.bill_payment p JOIN beta.bill b ON b.id=p.bill
 JOIN beta.occurrence o ON o.id=coalesce((
    SELECT e.replacement FROM beta.gregorian_occurrence_edit e WHERE e.original=p.occurrence AND e.replacement IS NOT NULL
     AND NOT EXISTS(SELECT FROM beta.gregorian_occurrence_edit n WHERE n.source=e.replacement AND n.replacement IS NOT NULL)
 ),p.occurrence)
 WHERE p.id=payment_arg AND p.owner_scope=actor::text;
END $$;

CREATE FUNCTION beta.bill_totals(actor bigint,bot_id bigint,year_arg integer)
RETURNS TABLE(bill uuid,name text,paid integer,amount_paise bigint)
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
BEGIN
 PERFORM beta.ui_owner(actor,bot_id);
 RETURN QUERY SELECT b.id,b.name,count(*)::integer,sum(p.amount_paise)::bigint
  FROM beta.bill_payment p JOIN beta.bill b ON b.id=p.bill
  WHERE p.owner_scope=actor::text AND p.removed_at IS NULL AND p.amount_paise>0
   AND p.paid_on BETWEEN make_date(year_arg,1,1) AND make_date(year_arg,12,31)
  GROUP BY b.id ORDER BY lower(b.name),b.id;
END $$;

-- All eight sorted sets of optional domains.
CREATE OR REPLACE FUNCTION beta.valid_preferences(settings jsonb) RETURNS boolean
LANGUAGE plpgsql IMMUTABLE SET search_path=pg_catalog,pg_temp AS $$
BEGIN
 IF jsonb_typeof(settings) IS DISTINCT FROM 'object' OR octet_length(settings::text)>8192 THEN RETURN false; END IF;
 RETURN beta.valid_preferences_v1(settings-ARRAY['learning','enabled_domains','morning_message'])
   AND (NOT settings ? 'learning' OR beta.valid_learning(settings->'learning'))
   AND (NOT settings ? 'enabled_domains' OR settings->'enabled_domains' IN
        ('[]'::jsonb,'["adhyayan"]'::jsonb,'["arogya"]'::jsonb,'["vittiya"]'::jsonb,'["adhyayan","arogya"]'::jsonb,
         '["adhyayan","vittiya"]'::jsonb,'["arogya","vittiya"]'::jsonb,'["adhyayan","arogya","vittiya"]'::jsonb))
   AND (NOT settings ? 'morning_message' OR (settings->'morning_message')::text ~ '^"([01][0-9]|2[0-3]):[0-5][0-9]"$');
END $$;

REVOKE ALL ON FUNCTION beta.bills(bigint,bigint),beta.bill_dates(bigint,bigint,uuid),beta.save_bill(bigint,bigint,text,uuid,date),
 beta.stop_bill(bigint,bigint,uuid),beta.bill_dues(bigint,bigint,date),beta.pay_bill(bigint,bigint,bigint,uuid,bigint,date,bigint,timestamp with time zone),
 beta.undo_bill_payment(bigint,bigint,uuid),beta.bill_totals(bigint,bigint,integer) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION beta.bills(bigint,bigint),beta.bill_dates(bigint,bigint,uuid),beta.save_bill(bigint,bigint,text,uuid,date),
 beta.stop_bill(bigint,bigint,uuid),beta.bill_dues(bigint,bigint,date),beta.pay_bill(bigint,bigint,bigint,uuid,bigint,date,bigint,timestamp with time zone),
 beta.undo_bill_payment(bigint,bigint,uuid),beta.bill_totals(bigint,bigint,integer) TO personal_gateway;
COMMIT;
