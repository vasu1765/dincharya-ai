# M11 work packages

Start only after the owner has accepted M10. Contract: [API](API.md). Screens: [DESIGN](DESIGN.md). Tools: [TOOLCHAIN](TOOLCHAIN.md). Tests: [TESTS](TESTS.md).

## 1. Packages

B1, B2 and B3 are the packages A, B and C of [API section 6](API.md#6-work-packages); their files, tests and order are defined there and only summarised here. Size: S, M or L against each other.

| Package | Owns | Needs | Size | Done when |
| --- | --- | --- | --- | --- |
| **B1** Database and release | `database/experimental/m11/`, release and upgrade scripts, `tools/l2test/{pg,runner,l3,api}.py` | M10 accepted | L | `--suite api` and all Telegram suites pass; upgrade, failure and rollback pass in L3 |
| **B2** Reads | splits R1 to R6, `dincharya/api/{__init__,reader,views}.py`, `tests/fixtures/api-v1/` | contract | L | Every endpoint has a view; Telegram texts unchanged; fixtures equal the contract |
| **B3** Service | `dincharya/api/app.py`, `ops/api*`, `scripts/personal-api.py`, hooks in `personal-operate.py` | M10 accepted | M | Token, errors and limits tested; port reached from Windows; a fault never delays the bot |
| **T1** Android scripts | `android-tools/`, `tests/test_android_tools.py` | tools installed, A1 | S | The drafts work with the real SDK and phone; ending a real build leaves no Java |
| **T2** Test backend | new `tools/l2test/api_backend.py`, its entry in `scripts/l2test.py` after B1 | B1, B2, B3 | S | One command starts and ends database, worker, simulated Telegram and API with invented data, and leaves no container |
| **T3** Phone journeys | `android/app/src/androidTest/` | T2, A3, A4, A5 | M | Layers V5 and V6 of TESTS pass on the owner's phone |
| **A1** Project | `android/` build files, wrapper, `gradle.properties`, `.gitignore`, `.gitattributes`, debug network file, one empty screen | tools installed | M | Clean build and second build; one screenshot test fails when a colour changes; versions in TOOLCHAIN confirmed or corrected; APK starts on the phone |
| **A2** Theme and navigation | `ui/theme/`, `ui/components/`, `ui/Navigation.kt`, `MainActivity.kt` | A1, DESIGN | M | Five parts reachable; light, dark, 200 % font; loading, empty, offline and error components |
| **A3** Data | `data/`, `core/Clock.kt`, token entry and storage | A1, fixtures of B2 | M | Reads all fixtures; the cache tests of TESTS section 5 pass |
| **A4** Dashboard and calendar | `ui/dashboard/`, `ui/calendar/` | A2, interfaces of A3 | L | Day, week, month, Panchang, schedules, in all states |
| **A5** The four other parts and status | `ui/learning/`, `ui/routines/`, `ui/bills/`, `ui/reflection/`, `ui/status/` | A2, interfaces of A3 | L | One summary screen each, details as in the contract, and "connection and bot" |
| **R** Review and release | `M11-RELEASE.md` | all | M | Fresh review of the whole difference; acceptance table of TESTS filled; owner page written |

Paths of A2 to A5 are below `android/app/src/main/java/app/dincharya/`; each package also owns the tests of its folders. One Gradle module: more would cost memory and bring nothing for one app. If DESIGN names other folders, DESIGN counts.

**Shared files.** Only A1 edits build files; others ask for a library. Only B1 edits `scripts/l2test.py` until it is merged. The contract changes only through the lead, in API.md and the fixtures together.

## 2. Order

```text
step 0   owner: M10 accepted, answers, tools, phone
step 1   A1 (with T1)        B1: SQL file first      B2              B3: image and port first
step 2   A2, then A3         B1: suite and upgrade   B2 on real SQL  B3
step 3   A4   A5             merge B1+B2+B3, all Telegram suites, L3
step 4   T2, then T3         fixes
step 5   R, owner installs
```

| Step | Agents | Limit |
| --- | --- | --- |
| 1 | 4: one Android, three backend | A1 alone in `android/` until it is merged |
| 2 | 4: A2 and A3 can run side by side | Both need the folders, not each other |
| 3 | 3: A4, A5, one for the merge | |
| 4, 5 | 2 | One phone, one database test at a time |

Two agents also work: one backend (B1, B2, B3), one Android (A1 to A5), then T and R together.

**The real limit is memory, not agents.** Builds, L2 and L3 share one lock. Agents write in parallel and test in a queue: each tests its own small part first, collects changes, and builds once. An Android agent that waits reads and writes code; it does not start a second build.

**Critical path:** B1 → merge → all Telegram suites and L3 → T2 → T3 → owner. The Android screens do not wait for it: they use the fixtures.

## 3. Rules for every package

- Own worktree and branch from the M11 branch; only own files; small commits. English, short, no new document except where named.
- Invented data. No Telegram number, token, serial number or phone picture in Git.
- Heavy work only through `idle-run.sh`. No emulator. No contact with the personal installation.
- Hand-over: commit, what was run with its result, what was not run, known limits. "Not run" is never written as passed.
- M11 writes nothing from the app. Ideas for writes go to the M12 list (API section 5).

## 4. First proofs

These can overturn the plan, so they come first and are reported at once.

| Proof | In | If it fails |
| --- | --- | --- |
| The version set builds | A1 | AGP 9.3.3, or wait for AGP 9.6 |
| Screenshot tool with AGP 9.4.1 | A1 | TESTS section 4: library without its plugin, then own comparison |
| A build fits into memory | A1 | Build in WSL with a limit (TOOLCHAIN section 5) |
| `adb reverse` from the phone to WSL | T1, with any small web server | Same Wi-Fi is **not** the way out; ask the owner about Tailscale early |
| New branch in `beta.ui_owner` | B1 | The API plan changes; stop B2 and B3 |
| Port through two Docker networks | B3 | API section 4 |

## 5. Needed from the owner before the start

| # | What | Minutes |
| --- | --- | --- |
| 1 | M10 accepted | |
| 2 | Nothing: the database step and the free FastAPI packages are decided (API section 7) | |
| 3 | Tools on Windows, with the Android licence (TOOLCHAIN section 4) | 15 |
| 4 | Phone: developer options, USB debugging, Android version (TOOLCHAIN section 10) | 5 |
| 5 | Decisions listed in DESIGN | see there |

Step 1 of the backend needs only 1.

## Found during M11, for M12

- **A full day blocks later appointments.** The overlap check reads at most 16 appointments of a day (`beta.ui_agenda_v2`, `daily_review.overlaps`). With 16 before the new time the bot prepares nothing and says "Please try again", which never helps. Proven on 1 January 2027 with M11's code; M10 has the same code. M12 needs a check of the exact time span in the database, used by Telegram and the app.
- **"Schedule Train on DATE at 8 PM" is refused.** The rule against buying things (`SERVICE` in `dincharya/intents.py`) also takes "schedule" before train, flight, hotel, cab, ticket or table. With a date and a time it is an appointment. M10 has the same rule.
