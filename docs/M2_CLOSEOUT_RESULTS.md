# Milestone 2 engineering closeout

**Engineering complete under the owner-approved revised scope.** Personal
operational acceptance and release activation are pending the separate
[attended session](M2_ATTENDED_RELEASE.md). Draft
[PR #23](https://github.com/vasu1765/dincharya-ai/pull/23) contains the closeout.

| Binding | Verified value |
| --- | --- |
| Owner exit decision | `dcf595f3f956fef175b72539f04c81c14f849ad9` |
| Previously tested engineering source | `64b4c89e0fada345556ed38774e9f0fa600bdbd4` |
| Exact native relay and preflight source | `da999f95829d5cf2ffb4696cf81a938e15e3dfcb` |
| Release register (231 source hashes) | `fd1160a9be5855ac64ac85d32577ad9afb3384fe619ffc66402dd6af753cae0d` |
| Owner-approved 72-entry disposition proposal | `fc2129393525c66eb62a0f1379ed1c458ea6e312f0037dfce50cb4541120885f` |
| Adopted ordered personal migrations 0001–0029 | `d1e09f76b2438dd54647d5aee8fff599e93413d9719713298034537f3b15976c` |
| Exact inactive rendered relay | `a8eaa133fcfdafd2bea1c5e567f39fa230a822e5eabc7f6081539972f71600da` |
| New checked-in relay execution policy | `3a8f9742eb0bf426fba97e496bbeb9f455dc68e63da9e8dbcba78eeea82991f7` |

The [formal disposition record](m2-integrated-owner-decisions.json) adopts 18
exact dependencies, preserves 51 historical or development artifacts, excludes
two obsolete activation artifacts, and records the relay as awaiting separate
real promotion. The ordered migration evidence is separate, so the original
72-entry proposal bytes and legacy 20-entry owner decision remain intact.
Every current Git blob and SHA-256 in the proposed 72-entry package matched.
Private legacy workflow exports, credentials, state, Code execution and personal
runtime data were outside scope. The two new relay retention configuration
artifacts are a promotion delta in the current release register. The source
proposal records the earlier Compose digest and remains immutable.

## Native relay qualification

The exact script returned 0 and reported full cleanup and unchanged Docker
inventory including images. It used the reviewed Acer daemon, pinned PG17 and
application images, and local n8n image
`sha256:6723b440354bb8e1395a1ecee12685fe03923f897bf6e4d5bb2c6c2bd2051697`
verified as n8n 2.47.3. PostgreSQL had no network and the relay/application
used an unpublished internal bridge. The relay had no IPv4 default route,
IPv6 disabled and only its own disposable SQLite volume. No Telegram or
application model client was initialized.

| Check | Observed scope |
| --- | --- |
| Workflow import and lineage | Exact repository bytes rendered and imported inactive. The inactive webhook returned 404. The two native nodes, names, wiring and internal DNS destination matched. No n8n credential row or mounted operator credential. |
| Request and response checks | Two signed journey requests traversed the relay. A signed echo with no pending request received 403 directly. Real n8n forwarded a rejection as HTTP 500 when presented with a bad signature on a pending envelope. The exact acknowledgement was required after authenticated callback. A substituted acknowledgement was rejected even after a real signed echo, and two fake replies without an echo were rejected. The journal and UI attempt count remained zero for the negative cases. |
| Application and exclusivity | Two competing connections denied, one per operator/worker role. One authenticated approval with a duration and offset committed through the exact journal path. One fake reminder and one paired receipt. Two signed foreign/forged identities denied without relay or application writes. |
| Restart and replay | Restarted the same n8n container and reauthenticated its synthetic owner. The exact active workflow and version persisted. The new application process reopened the same independently pinned journal and saw the durable polling cursor. One signed callback replay caused zero duplicate decisions and zero additional fake reminders. |
| Execution retention | The final fixture saw seven soft-deleted executions and seven stored bodies initially and zero unmarked rows. The included one-minute native prune policy reduced both execution tables to zero within the 85-second observation bound. The sole active workflow and zero credential rows persisted. This establishes bounded logical retention. It does not certify SQLite media erasure. |

The original fixture asserted the returned cursor after `ack`. The stored
function returns its pre-ack row, so the corrected fixture verifies the
committed value using `check` and a fresh application session. An additional
run found five finished SQLite execution rows still present with normal save
flags disabled. The final run demonstrated the rows are initially marked for
deletion. Critical production relay retention therefore uses the same verified
one-minute hard-prune configuration, while the original workflow digest
remains unchanged. Apply the policy only to the separately reviewed relay scope.
[n8n execution settings](https://docs.n8n.io/hosting/configuration/environment-variables/executions/),
[n8n execution pruning](https://docs.n8n.io/hosting/scaling/execution-data/).

```bash
python3 -B scripts/review-source-adoption.py --verify-decisions
python3 -B scripts/review-source-adoption.py --verify-m2-closeout
sha256sum -c docs/daily-release.sha256
REV=da999f95829d5cf2ffb4696cf81a938e15e3dfcb bash tests/native_fresh_recovery.sh relay
```

Focused offline checks covered altered proposal digest and duplicate decision
rejection, exact Compose retention config resolution, and a synthetic run of
the owner read-only preflight. That preflight issued only one `docker info` and
three `docker image inspect` calls against the fixture stub. A symlinked STOP
failed before Docker. Source scanning and shell syntax passed. Previous 660
resolved offline cases, the additional 94 changed-path cases and native
algorithm/checkpoint/recovery results carry forward at their recorded exact
scopes. Migrations and application/calendar/workflow code are byte-unchanged
from the previously tested engineering source. The rest of this closeout adds
records, fixture checks, the verified retention environment and the owner
preflight and handoff.

## Accepted scope

The retained Delhi algorithm pathway covers ordinary monthly and named annual
Tithi recurrence, all 30 ordinals, both Pakshas, Amanta and Purnimanta,
supported Adhika cases and historical instant/sunrise anniversary mappings.
Existing guardrails and direct evidence remain in force. Future publisher
comparisons are optional diagnostics. Actual profile authorization, approved
forecast windows and publication remain separately scoped.

The owner explicitly deferred full festival and religious observance automation,
Mahadvadashi, Parana/Hari Vasara and unsupported Kshaya. The ordinary
Ekadashi predicates remain review-only and unsupported observance requests stay
withheld. These owner-approved deferrals are outside M2 exit. Live host readiness,
source promotion, actual custody, role provisioning, personal migration and
activation remain separate gates. No Milestone 3 implementation is included.
