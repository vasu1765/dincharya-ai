-- Finite Delhi ordinary Krishna Dashami policy. Public generated calendar, not owner schedules.
BEGIN;
DO $$ BEGIN
 IF current_database()<>'dincharya_personal_candidate' OR current_setting('server_version_num')::int/10000<>17
 THEN RAISE EXCEPTION 'personal PG17 required'; END IF;
END $$;
SET LOCAL ROLE personal_executor;

CREATE TABLE beta.monthly_dashami_calendar (
 convention text NOT NULL CHECK(convention IN ('amanta','purnimanta')),
 day date NOT NULL CHECK(day BETWEEN DATE '2027-01-01' AND DATE '2028-12-31'),
 lunation_cycle integer NOT NULL CHECK(lunation_cycle>0),
 PRIMARY KEY(convention,lunation_cycle),
 UNIQUE(convention,day)
);
-- BEGIN GENERATED CALENDAR
INSERT INTO beta.monthly_dashami_calendar (convention,day,lunation_cycle) VALUES
 ('amanta',DATE '2027-01-02',333),
 ('amanta',DATE '2027-03-02',335),
 ('amanta',DATE '2027-04-01',336),
 ('amanta',DATE '2027-05-01',337),
 ('amanta',DATE '2027-05-31',338),
 ('amanta',DATE '2027-06-29',339),
 ('amanta',DATE '2027-07-29',340),
 ('amanta',DATE '2027-08-27',341),
 ('amanta',DATE '2027-09-25',342),
 ('amanta',DATE '2027-11-23',344),
 ('amanta',DATE '2027-12-22',345),
 ('purnimanta',DATE '2027-01-02',334),
 ('purnimanta',DATE '2027-03-02',336),
 ('purnimanta',DATE '2027-04-01',337),
 ('purnimanta',DATE '2027-05-01',338),
 ('purnimanta',DATE '2027-05-31',339),
 ('purnimanta',DATE '2027-06-29',340),
 ('purnimanta',DATE '2027-07-29',341),
 ('purnimanta',DATE '2027-08-27',342),
 ('purnimanta',DATE '2027-09-25',343),
 ('purnimanta',DATE '2027-11-23',345),
 ('purnimanta',DATE '2027-12-22',346),
 ('amanta',DATE '2028-01-21',346),
 ('amanta',DATE '2028-02-19',347),
 ('amanta',DATE '2028-03-20',348),
 ('amanta',DATE '2028-04-19',349),
 ('amanta',DATE '2028-05-19',350),
 ('amanta',DATE '2028-06-17',351),
 ('amanta',DATE '2028-07-17',352),
 ('amanta',DATE '2028-09-14',354),
 ('amanta',DATE '2028-10-13',355),
 ('amanta',DATE '2028-11-12',356),
 ('amanta',DATE '2028-12-11',357),
 ('purnimanta',DATE '2028-01-21',347),
 ('purnimanta',DATE '2028-02-19',348),
 ('purnimanta',DATE '2028-03-20',349),
 ('purnimanta',DATE '2028-04-19',350),
 ('purnimanta',DATE '2028-05-19',351),
 ('purnimanta',DATE '2028-06-17',352),
 ('purnimanta',DATE '2028-07-17',353),
 ('purnimanta',DATE '2028-09-14',355),
 ('purnimanta',DATE '2028-10-13',356),
 ('purnimanta',DATE '2028-11-12',357),
 ('purnimanta',DATE '2028-12-11',358);
-- END GENERATED CALENDAR
CREATE TABLE beta.monthly_dashami_rule (
 rule uuid PRIMARY KEY REFERENCES beta.lunar_schedule,
 convention text NOT NULL CHECK(convention IN ('amanta','purnimanta'))
);
GRANT SELECT ON beta.monthly_dashami_calendar,beta.monthly_dashami_rule TO personal_backup;

CREATE FUNCTION beta.ui_draft_monthly_dashami(actor bigint,bot_id bigint,req bigint,name text,
 tod time,offs integer[],conv text,birth_basis text)
RETURNS TABLE(proposal uuid,ticket uuid,day date)
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE forecast date; p uuid; t uuid; ep uuid; existing beta.proposal; l beta.lunar_schedule;
BEGIN
 ep:=beta.ui_owner(actor,bot_id);
 IF conv IS NULL OR conv NOT IN ('amanta','purnimanta') OR birth_basis IS NULL
    OR birth_basis NOT IN ('instant','sunrise') OR tod IS NULL OR extract(second FROM tod)<>0 THEN
   RAISE EXCEPTION 'monthly policy not reviewed'; END IF;
 SELECT * INTO existing FROM beta.proposal r WHERE r.request_id=req;
 IF FOUND THEN
   IF existing.epoch<>ep OR NOT EXISTS(SELECT FROM beta.monthly_dashami_rule r WHERE r.rule=existing.id AND r.convention=conv)
   THEN RAISE EXCEPTION 'monthly request mismatch'; END IF;
   forecast:=existing.starts;
 ELSE
   SELECT c.day INTO forecast FROM beta.monthly_dashami_calendar c WHERE c.convention=conv
     AND (c.day+tod) AT TIME ZONE 'Asia/Kolkata'>now()
     AND c.day<=(now() AT TIME ZONE 'Asia/Kolkata')::date+400
   ORDER BY c.day LIMIT 1;
   IF NOT FOUND THEN RETURN; END IF;
 END IF;
 SELECT d.proposal,d.ticket INTO STRICT p,t FROM beta.ui_draft(actor,bot_id,req,name,'once',forecast,tod,offs) d;
 IF t IS NOT NULL THEN
   INSERT INTO beta.lunar_schedule VALUES(p,'delhi-krishna-dashami-monthly-2027-2028-v1','ordinary',false,birth_basis,'review');
   INSERT INTO beta.monthly_dashami_rule VALUES(p,conv);
 END IF;
 SELECT * INTO STRICT l FROM beta.lunar_schedule WHERE rule=p;
 IF l.basis<>birth_basis OR NOT EXISTS(SELECT FROM beta.monthly_dashami_rule r WHERE r.rule=p AND r.convention=conv)
 THEN RAISE EXCEPTION 'monthly request mismatch'; END IF;
 RETURN QUERY SELECT p,t,forecast;
END $$;
REVOKE ALL ON FUNCTION beta.ui_draft_monthly_dashami(bigint,bigint,bigint,text,time,integer[],text,text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION beta.ui_draft_monthly_dashami(bigint,bigint,bigint,text,time,integer[],text,text) TO personal_gateway;

-- Project both reviewed lunar policies through the existing occurrence/slot ledger.
CREATE OR REPLACE FUNCTION beta.project_lunar(p beta.proposal) RETURNS void LANGUAGE sql
SET search_path=pg_catalog,pg_temp AS $$
 WITH days AS (
  SELECT r.day
  FROM beta.lunar_schedule l JOIN beta.lunar_reference r USING(lunar_key,month_kind)
  WHERE l.rule=p.id AND l.annual AND (r.selection='single' OR r.selection=l.repeated)
  UNION ALL
  SELECT c.day FROM beta.monthly_dashami_rule m
  JOIN beta.monthly_dashami_calendar c ON c.convention=m.convention WHERE m.rule=p.id
 ), eligible AS (
  SELECT (day+p.at_time) AT TIME ZONE 'Asia/Kolkata' AS starts FROM days
  WHERE p.state='active' AND day>p.starts
  AND day<=(now() AT TIME ZONE 'Asia/Kolkata')::date+400
 ), inserted AS (
  INSERT INTO beta.occurrence(rule,starts) SELECT p.id,starts FROM eligible WHERE starts>now()
  ON CONFLICT DO NOTHING RETURNING id,starts
 )
 INSERT INTO beta.slot(occurrence,minutes,due)
 SELECT id,x,starts-x*interval '1 minute' FROM inserted CROSS JOIN unnest(p.offsets) x
 WHERE starts-x*interval '1 minute'>now()
$$;

CREATE OR REPLACE FUNCTION beta.ui_rule_page(actor bigint,bot_id bigint,page integer)
RETURNS TABLE(id uuid,revision integer,title text,frequency text,starts date,at_time time,
              offsets integer[],next_start timestamptz,total bigint)
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE ep uuid;
BEGIN
 ep:=beta.ui_owner(actor,bot_id);
 IF page IS NULL OR page NOT BETWEEN 1 AND 17 THEN RAISE EXCEPTION 'invalid rule page'; END IF;
 RETURN QUERY WITH rules AS (
   SELECT p.* FROM beta.proposal p WHERE p.epoch=ep AND p.state='active'
   AND (p.frequency<>'once' OR EXISTS(SELECT FROM beta.lunar_schedule l WHERE l.rule=p.id AND l.annual)
        OR EXISTS(SELECT FROM beta.monthly_dashami_rule m WHERE m.rule=p.id)
        OR EXISTS(SELECT FROM beta.occurrence o WHERE o.rule=p.id AND o.enabled AND o.starts>now()))
   ORDER BY p.starts,p.at_time,p.id LIMIT 100
 ), visible AS (
   SELECT p.*,count(*) OVER () AS total FROM rules p ORDER BY p.starts,p.at_time,p.id
   OFFSET ((page-1)*6) LIMIT (CASE WHEN page=17 THEN 4 ELSE 6 END)
 )
 SELECT p.id,p.revision,p.title,CASE WHEN m.rule IS NOT NULL THEN 'lunar monthly'
      WHEN l.annual THEN 'lunar annual' WHEN l.rule IS NOT NULL THEN 'lunar once'
      ELSE p.frequency END,p.starts,p.at_time,p.offsets,
      (SELECT min(o.starts) FROM beta.occurrence o WHERE o.rule=p.id AND o.enabled AND o.starts>now()),p.total
 FROM visible p LEFT JOIN beta.lunar_schedule l ON l.rule=p.id
 LEFT JOIN beta.monthly_dashami_rule m ON m.rule=p.id ORDER BY p.starts,p.at_time,p.id;
END $$;
COMMIT;
