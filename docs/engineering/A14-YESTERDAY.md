# A14 · Yesterday’s calendar and reminder outcomes

This development draft follows A13 (#71). The ordered release rehearsal starts with the card schema at e0045. The five personal installation candidates end at e0044.

`/yesterday`, “What did I have yesterday?” and “कल क्या था?” show retained appointments whose start was on the previous calendar day in India.
Each appointment shows the scheduled time and the state of each standard reminder, in due order.
A Telegram receipt means sent. Unknown delivery remains unconfirmed. A cancelled slot counts as missed only with the matching late record.
A skipped or moved-away occurrence without an attempt or late record is hidden. Times at midnight belong to the new day.
The first fifteen appointments fit in one response and overflow is marked. This is a view of retained rows. It cannot reconstruct erased rows, certify reading,
prove completion or list separate Later and morning messages. Bare `kal` remains ambiguous. Past weekdays and navigation are still open.

## Qualification on WSL

The initial worker run exposed a rejected slash command. The command allowlist and read-intent dispatch now cover the same exact requests.
The fixture inserts its own immutable occurrences and uses existing notice tickets to avoid generating a second warning.
`scripts/l2test.py --suite history` passed with PostgreSQL 17 and the worker against simulated Telegram. Checks cover both boundaries,
the three reminder results, a deliberately cancelled occurrence, multiple languages, tomorrow and unchanged slots and proposals.
The focused presentation and help checks passed. Sixty-seven upgrade and rehearsal checks also passed.

`scripts/l3test.py rehearsal --case L3-HISTORY-UPGRADE` passed in 333.7 seconds. The synthetic e0045 database already had a study card,
a reflection question, a bill payment, activity and a pending reminder. The runner injected failure after e0046, verified presence of the function,
rolled back and verified its absence and the original inventory. After retry and restore it checked one delivery, read yesterday
and revealed the retained answer. Scoped containers, volumes and restore directories were empty after cleanup.

## Stack after the A13 follow-up

The e0045_00 checksum is unchanged. Include e0045_01 after it, before e0046. The two-file A13 stage passed its own full populated recovery rehearsal.
After carrying the additional function into the input fixture, the previous-day worker case passed again in 13.7 seconds. The e0046 reader is unchanged.
The earlier L3 result above used the original populated e0045 fixture. Both candidate layers remain outside personal M9.
