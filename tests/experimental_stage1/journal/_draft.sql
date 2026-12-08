-- Include: reserve a preview for a civil 'once' proposal through the real gateway entry points.
-- In : :req (request id)  :day_off (days from today, IST)  :'tod'  :dur (minutes or NULL)  :msg (preview message id)
-- Out: :np (proposal id)  :tk (preview ticket)
:gw
SELECT proposal AS np, ticket AS tk FROM beta.ui_draft_v2(101,102,:req,'Stage1 journal fixture','once',
  t_e0034.day(:day_off),:'tod',ARRAY[0],:dur) \gset
SELECT beta.ui_finish(101,102,:'tk',true,:msg) AS fin \gset
:su
SELECT t_e0034.must(:'fin'='t','fixture preview finish') \g /dev/null
