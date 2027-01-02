# M12: test log and open work

State of 2 January 2027, 15:45 IST. Branch `development/m12-integration-01`, draft PR #85. **On hold: not qualified.** Logs stay on the laptop under `~/dincharya-handoff/logs/` (`m12-rc1`, `m12-codex`, `m12-b`); they are not in Git.

## Passed

| Revision | What |
| --- | --- |
| `00d80c6` | Offline 3,279 in one run; L2 actions 17, notify 10, api-http 10 |
| `ad53424` | L3-M12-UPGRADE with rollback and phone rows, L3-RENEWAL, L3-DAILY-RESTORE, L3-CODE-SESSION |
| `ad53424` | Offline 3,295, split over several runs: 17 cases of `test_hybrid_launchers` failed in a checkout under `/tmp`. Outside it 44 of 45 passed, and the last one with umask 022 |
| `25589e8` | All app unit, screen and picture tests |
| Lab app `7393c39`, over Tailscale | Service away for 150 s, airplane mode for 25 s: came back by itself. Screen proven off: no loss |

## Failed or not shown yet

| What | State |
| --- | --- |
| Network of the app in Doze | 0 of 3 looks answered while Doze was proven; connected about 7 s after the last of them. Android blocks it. Open: does a real reminder in Doze deliver its receipt? |
| L2-NOT-COVERED | 14 of 15 in `notify`: the case collides with schedules of earlier cases |
| Reminders on the phone: background, screen off, process ended, Doze, restart | Open at the newest version |
| Journeys on the phone against the real service and bot | Open |
| Wi-Fi off and on, several hours of use, restart of the laptop | Open |
| All suites, the upgrade and the restores at the final revision | Open |
| Update of the installed app 0.11.0 to this version with its data | Open |

## Rules learned

- Over wireless debugging `adb reverse` is lost when the screen goes off. Phone tests use the private address.
- A phone state is changed only when its undo already waits on the phone.
- On a charger the phone wakes when the test takes the power away. A case must prove its own state.
- Two jobs must not use port 8788 at once: everything goes through `idle-run.sh`.
