# A13 · Practice your own questions

Development package after M9. Keep the five earlier upgrade pins in order. The candidate needs a release decision before installation.

With learning enabled, open a topic and send `/card Grammar / Cases | Which case marks a direct object? | Accusative`.
Review the whole card before Save. Discard leaves the topic alone. A repeated question within the topic keeps the first answer.
Use `/recall Grammar / Cases`, then **Reveal**, then **Recalled** or **Again**. Unseen cards come first, then cards marked Again,
then the oldest recalled. This is self-practice. The first rating stands after a restart. A rating leaves study progress and reminder dates alone.
The existing `/quiz` route still uses its local fixtures. Personal export contains the questions, answers and ratings. Telegram receives the
preview and revealed text. No inference or external learning service is needed.

## Synthetic evidence

On disposable PG17 and the actual offline worker, `scripts/l2test.py --suite cards` passed both the button journey and export.
The tests cover discard, duplicate saves, forged and opposing ratings, restart, turning learning off and joining the exported attempts to a card.
A regression test reproduced the earlier takeover of /quiz. Separate /recall routing fixes it. All seven card tests passed.

`scripts/l3test.py rehearsal --case L3-CARDS-UPGRADE` starts from e0044 populated with a goal, reflection question, payment, routine and reminders.
Two earlier harness assertions used the wrong inventory name and a truncated save message. After correction the full rehearsal passed,
including failure injection, rollback to the previous inventory, retry with only e0045, backup restore, one pending delivery,
and saving and revealing a card on the earlier topic. Final scoped inventory was empty. Fourteen session checks passed.
The e0045 schema and procedure belong to this draft only. Keep personal upgrades through M9 on their own revisions.

The first version uses plain text and a vertical bar as a field separator. Card editing, bulk import and automatic plan changes are outside this draft.

## Answer delivery and self-rating after a crash

An attempt reserves the answer before Telegram returns its receipt. The first implementation treated this reservation as a reveal in the export.
The follow-up e0045_01 keeps e0045_00 byte-for-byte and fences the original request. It cannot reserve a second reply using the same update number.
A later Reveal with no confirmed send directs the owner to a fresh /recall. A confirmed send directs the owner to the answer's rating controls.
A repeated rating reports the original choice. Export sets revealed only for a received sendMessage matching the original answer request and epoch.

The revised L2-AD-CARDS-EXPORT exercised a crash window before the outgoing answer ticket, a delivered answer with a lost receipt,
a failed rating on that unconfirmed message, a restart and an ordinary reveal with Again. The first synthetic check assumed chronological
order within one exported minute. Comparing by the attempt UUID instead verifies precisely which answer has the receipt.
The final case passed on disposable PostgreSQL 17 through the actual worker. The export contained three attempts, one confirmed answer and one rating.
The populated M9 → card rehearsal was repeated only for the changed migration path. Both pinned files, e0045_00 and e0045_01,
passed L3-CARDS-UPGRADE in 356.3 seconds including failure injection, rollback, retry, backup comparison and retained-topic use.
The scoped inventory was empty. The earlier result above covers the initial draft only.
