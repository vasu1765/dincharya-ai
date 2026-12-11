-- Include: reserve and finish a preview for a civil 'once' proposal through the real gateway entry points.
-- In : :req :day_off :'tod' :dur (minutes or NULL) :msg (preview message id)    Out: :np (proposal id), :tk (ticket)
-- Requires the gateway session lock (SELECT beta.acquire() under :gw earlier in the same psql session).
:gw
SELECT proposal AS np, ticket AS tk FROM beta.ui_draft_v2(101,102,:req,'Contract fixture','once',
  t_c.day(:day_off),:'tod',ARRAY[0],:dur) \gset
SELECT beta.ui_finish(101,102,:'tk',true,:msg) AS fin \gset
:su
SELECT t_c.must(:'fin'='t','fixture preview finish') \g /dev/null
