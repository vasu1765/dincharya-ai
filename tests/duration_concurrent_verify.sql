DO $$ BEGIN
 IF (SELECT count(*) FROM beta.occurrence o JOIN beta.proposal p ON p.id=o.rule
     WHERE p.request_id IN (207,208))<>1
 OR (SELECT count(*) FROM beta.projection_conflict c JOIN beta.proposal p ON p.id=c.rule
     WHERE p.request_id IN (207,208))<>1
 OR (SELECT count(*) FROM beta.slot s JOIN beta.occurrence o ON s.occurrence=o.id
     JOIN beta.proposal p ON p.id=o.rule WHERE p.request_id IN (207,208))<>1
 THEN RAISE EXCEPTION 'concurrent overlap was not isolated'; END IF;
END $$;
