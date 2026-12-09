-- Include: reserve and acknowledge ONE occurrence offer through the real gateway entry points.
-- In : :'review' (occurrence review id)  :'tag' (probe suffix)  :origin (preview message id)   Out: :'offer'
-- Probes recorded: res-<tag> (offer id or norow) and fin-<tag> (finish result).
:gw
SELECT beta.acquire() AS gw_ok \gset
SELECT t_u.reserve('res-'||:'tag',9001,9002,:'review'::uuid);
:su
SELECT val AS offer FROM t_lr.obs WHERE lbl='res-'||:'tag' \gset
:gw
SELECT t_u.finish('fin-'||:'tag',9001,9002,:'offer'::uuid,:origin);
:su
