# M12 Android and Telegram · owner acceptance

**Hold for qualification.** Check the [test log and open work](m12/HANDOFF.md) before using the commands. Installation, restart of personal services, pairing, network configuration and real messages are owner steps. Keep the M11 folder and its backups.

M12 uses the M11 database on the laptop. e0050 adds the inbox for changes and e0051 adds phone reminders and receipts. The app sends the same requests to the bot that Telegram uses. A preview expires in 15 minutes. If a save loses its answer, check its status or Today before entering it again.

## Check the folder

Run in the detached release folder. The last twelve characters of the folder name must match the first twelve of the accepted revision. Use the same folder throughout. Allow time for the backup, rehearsal and the next approval window. Start outside 02:45–04:15 IST.

```bash
P=~/venvs/m2-context-safe/bin/python
REV=$(git rev-parse --short=12 HEAD)
test "${PWD##*-}" = "$REV" &&
  test -z "$(git status --porcelain)" &&
  "$P" -B scripts/regenerate-release-manifest.py --check &&
  (cd database/experimental/m12 && sha256sum -c MANIFEST.sha256)
```

## Owner installation after acceptance of the candidate

Use the signed build for this exact revision. Confirm the phone is unlocked. Check the APK package before updating. The installer requires the existing Android signing key and keeps the app data. Follow the [private link procedure](m12/CONNECT.md#4-steps-of-the-owner-for-tailscale) if setup is still needed. Use the owner's private HTTPS address where indicated.

```bash
"$P" -B scripts/personal-operate.py disable &&
  "$P" -B scripts/upgrade-session.py upgrade &&
  "$P" -B scripts/personal-operate.py enable
```

At the upgrade prompt type `upgrade`. Wait for the completion message and STOP before enabling. After approval opens, check the expected revision, next expiry, service status and Telegram. On failure follow [recovery](PERSONAL-UPGRADES.md) and stop before enabling. A pre-cutover migration failure can be recovered with `"$P" -B scripts/upgrade-session.py rollback` from this same checkout. After cutover preserve new writes and repair forward.

```bash
"$P" -B scripts/personal-api.py status
"$P" -B android-tools/install.py --personal
"$P" -B scripts/personal-api.py pair https://YOUR-PRIVATE-HOST.ts.net
```

Run the pairing step only to change the saved address or renew pairing. Scan the terminal picture privately and tap Connect. A lab build is for invented data only. Start with Telegram only. Turn on the phone channel after checking Android alarm and notification access.

## Personal checks

Use an invented title for the tests. Record each outcome and the revision without copying personal content.

- [ ] Telegram answers /today, /rules and /status. Existing schedules and reminder buttons still work.
- [ ] Open Today away from the cable. Follow Next up and return. At normal and doubled font size reach the last row with both navigation styles. Check TalkBack focus through the review and both buttons.
- [ ] Enter a sentence. Choose a date and time, check Title, then go back and verify the words remain. Check changes and conflicts before saving. Decline once and verify nothing changed.
- [ ] Create a test schedule in one channel, edit it in the other, pause, resume and check one changed date, a skipped date and its restoration. Check the series and each exception before confirming.
- [ ] Disconnect, read the age of the saved list, then reconnect. If a result was pending, check its status and verify one copy after reopening.
- [ ] Check Telegram only, phone first and both. With phone first, a reminder already armed can ring offline. A running laptop may send a Telegram backup when the receipt is late. Press Done once and verify both channels agree.
- [ ] Use Later offline, reconnect, check the waiting line clears and the new time wins. Cancel the invented entry. Check the next reminder and return to the preferred channel.
- [ ] Check Hindi or Hinglish, hidden amounts, a large-font form and a dark launch. Verify status, maintenance and restore evidence after the next scheduled cycle.

Record any missing, duplicate or late reminder with time and channel. Keep Telegram only if the phone fails to arm. Never send a token, a pairing picture or a personal backup in a report.
