-- In: tag, kind, day_offset, msg. Out: proposal, ticket, ep, offer, pairs, finished.
SELECT proposal,ticket,epoch AS ep FROM t_u.initial_draft(:'tag',:'kind',:day_offset) \gset
:gw
SELECT beta.acquire() AS owned_gateway \gset
SELECT out_offer AS offer,out_pairs AS pairs FROM beta.offer_override(9001,9002,:'proposal') \gset
SELECT beta.ui_finish(9001,9002,:'ticket',true,:msg) AS finished \gset
SELECT beta.journal_override_binding(9001,9002,:'offer',:msg)::text AS bind \gset
:su
