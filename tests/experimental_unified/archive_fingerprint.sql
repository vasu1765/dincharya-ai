SELECT encode(sha256(convert_to(jsonb_build_object(
  'occurrences',e0034_restore.occurrence_digest('beta'),
  'slots',(SELECT jsonb_agg(to_jsonb(x) ORDER BY id) FROM beta.slot x),
  'reviews',(SELECT jsonb_agg(to_jsonb(x) ORDER BY id) FROM beta.occurrence_review x),
  'offers',(SELECT jsonb_agg(to_jsonb(x) ORDER BY id) FROM beta.occurrence_offer x),
  'pairs',(SELECT jsonb_agg(to_jsonb(x) ORDER BY offer,ord) FROM beta.occurrence_offer_pair x),
  'decisions',(SELECT jsonb_agg(to_jsonb(x) ORDER BY review) FROM beta.occurrence_decision x),
  'decision_rows',(SELECT jsonb_agg(to_jsonb(x) ORDER BY review,occurrence)
                    FROM beta.occurrence_decision_row x),
  'refusals',(SELECT jsonb_agg(to_jsonb(x) ORDER BY operation) FROM beta.occurrence_refusal x),
  'intents',(SELECT jsonb_agg(to_jsonb(x) ORDER BY operation) FROM beta.journal_intent x),
  'markers',(SELECT jsonb_agg(to_jsonb(x) ORDER BY operation) FROM beta.journal_operation x)
)::text,'UTF8')),'hex');
