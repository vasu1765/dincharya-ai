-- Include: age ONE offer past its expiry. Fixture only: the frozen-column trigger is disabled for this single UPDATE inside the
-- scenario transaction (rolled back), because the real clock cannot be advanced. In : :'offer'
ALTER TABLE beta.occurrence_offer DISABLE TRIGGER occurrence_offer_transition;
UPDATE beta.occurrence_offer SET expires=clock_timestamp()-interval '1 second' WHERE id=:'offer'::uuid;
ALTER TABLE beta.occurrence_offer ENABLE TRIGGER occurrence_offer_transition;
