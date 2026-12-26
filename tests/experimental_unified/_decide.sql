-- Include: attest the exact intent through the real attestor entry point, then decide through the real gateway entry point.
-- In : :'op' :'offer' :origin :'decision' (accept_override|skip) :req :'tag'     Probe recorded: dec-<tag>
:at
SELECT t_u.attest(:'op'::uuid,:'offer'::uuid,:'decision',:req);
:gw
SELECT t_u.decide('dec-'||:'tag',:'op'::uuid,9001,9002,:'offer'::uuid,:origin,:'decision',:req);
:su
