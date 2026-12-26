-- Include: preview (real gateway entry points) + offer + override binding for a civil 'once' proposal.
-- In : :req :day_off :'tod' :dur :msg   (the gateway session lock must be held: SELECT beta.acquire() under :gw earlier)
-- Out: :np (proposal) :tk (ticket) :o (offer) :pc (pair count) :bind (binding text)
\ir ../_draft.sql
:gw
SELECT out_offer AS o, out_pairs AS pc FROM beta.offer_override(101,102,:'np') \gset
SELECT b::text AS bind FROM (SELECT beta.journal_override_binding(101,102,:'o',:msg) b) q \gset
:su
