-- Include: re-freeze ONE offer under another owner's chat. Fixture only: the authority table holds a single owner, so a second
-- owner cannot exist; the frozen-column trigger is disabled for this single UPDATE inside the scenario transaction (rolled back).
-- In : :'offer'
ALTER TABLE beta.occurrence_offer DISABLE TRIGGER occurrence_offer_transition;
UPDATE beta.occurrence_offer SET chat=9003 WHERE id=:'offer'::uuid;
ALTER TABLE beta.occurrence_offer ENABLE TRIGGER occurrence_offer_transition;
