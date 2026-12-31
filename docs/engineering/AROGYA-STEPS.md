# Owner-written routine steps

Development candidate after M9 with the separate e0047 SQL in
`database/experimental/routine_steps`. The migration is pinned for development. The sequential M7–M9 release candidates keep their original schema.
Pair this branch's personal exporter with the schema containing e0047.

With Arogya enabled, choose an existing routine from `/arogya`. For example, send
`/steps Walk | Pack bag | Take keys` and check the preview. **Save** stores the steps in order.
`/steps Walk` reads them. Send the whole revised list to replace it, or send
`/steps Walk | -` and press **Clear** to remove it. **Cancel** leaves the previous list in place.
The list accepts up to eight single-line steps of 120 characters each. The pipe character separates steps.
The preview expires on worker restart. Saved lists survive a restart. A stale preview needs a fresh command.

Only the owner supplies the text. Displaying a checklist leaves completion, duration, weekly counts,
schedules and reminders alone. Turning routines off hides the steps. Stopping a routine preserves its
list for reactivation. Personal export includes saved steps for both active and stopped routines.

Offline tests in `tests/test_routine_steps.py` use the M7 synthetic world. The opt-in case
`tools.l2test.routine_steps.CASES` exercises the disposable worker with e0047 and invented data.

The disposable worker case `scripts/l2test.py --suite steps` passed on PG17 with simulated Telegram in 20.0 seconds.
The worker saved and read two steps after a forced restart, exported their exact order and scripts to a private synthetic folder,
rejected an old preview after an intervening edit, cleared the list and rejected a request after opt-out.
The zero-record check verifies that saving a list never counts as completing the activity. Fifty-five focused checks passed.

This branch starts at the M9 draft and applies only its own routine migration on the opt-in fixture.
The populated M9 to e0047 rehearsal passed with `scripts/l3test.py rehearsal --case L3-STEPS-UPGRADE`
in 369.4 seconds on disposable PG17. Injected failure rolled back to the original inventory.
After retry and restore, the worker delivered one pending reminder once, retained the payment, question
and routine count, and saved and read back an English and Hindi list. The completion rows matched before
and after Save. The scoped inventory ended empty. Combining optional drafts still needs a separate rehearsal.
