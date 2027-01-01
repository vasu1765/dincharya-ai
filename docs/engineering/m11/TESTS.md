# M11 test plan

It extends the present harness: `unittest`, `scripts/run-tests.py`, `scripts/l2test.py`, `scripts/l3test.py`. No pytest, no cloud devices. Endpoints and database: [API](API.md). Screens: [DESIGN](DESIGN.md). Tools: [TOOLCHAIN](TOOLCHAIN.md).

## 1. Layers

| # | Layer | Runs | Proves | Time |
| --- | --- | --- | --- | --- |
| V1 | Offline Python | WSL, `run-tests.py` | View functions with a fake reader and a fixed `now`; token, errors, 405; the Android scripts | seconds; the full suite about one minute |
| V2 | API contract, `l2test.py --suite api` | WSL, disposable PostgreSQL 17, real worker, simulated Telegram | Same facts in Telegram and API; nothing is written | 5 min |
| V3 | App logic on the JVM | Windows, `build.py unit` | Parsing, cache, age of data, dates, words for codes, view models | 3 min |
| V4 | Compose screens without a phone | Windows, `build.py unit` and `screens` | Navigation, all states, font size, dark mode, TalkBack labels, pictures | 5 min |
| V5 | On the phone, without a backend | `build.py test-apk`, `install.py --tests` | Keystore, real storage, process end, Android version | 3 min |
| V6 | Phone to disposable database | `e2e.py` | The whole path | 5 min |
| V7 | Release | `l3test.py`, `idle-run.sh` | Upgrade M10 → M11, rollback, API start and stop | as for M10 |
| V8 | Owner | phone | It is useful and readable | 10 min |

Times of V2 to V6 are limits to aim at, not measurements. Every command has a hard limit: 20 minutes for a build, 5 for the phone tests.

**What runs after which change**

| Change | Run |
| --- | --- |
| `dincharya/api/**` | V1, then `--suite api` |
| SQL, `beta.ui_owner` | V1, `--suite api`, **all** Telegram suites, V7 |
| A split R1 to R6 | V1, and the Telegram suite of that part |
| `android/` logic | V3 |
| `android/` screens or theme | V3, V4 |
| Token, cache or network code in the app | V3, V5, V6 |
| Contract (API section 3) | V1, `--suite api`, V3, V6 |
| `android-tools/` | `run-tests.py -p test_android_tools.py`; with `DINCHARYA_WINDOWS_TESTS=1` for the calls to Windows |
| Words in a document | nothing |
| Candidate for the owner | everything once |

V2 to V7 are heavy: start them through `~/dincharya-handoff/tools/idle-run.sh`, one at a time. For V6 that includes the backend, the phone test and the end of both.

## 2. API contract (V2)

The suite `api` follows the other suites: a list `CASES` in `tools/l2test/api.py`, one `Env`, an independent SQL read through `env.q`. `Env` already starts PostgreSQL, the real worker and the simulated Telegram. New is only the API beside them, on a free loopback port, with its own login and a random token.

| Case | Steps | Check |
| --- | --- | --- |
| API-CROSSOVER | The simulated user sends "Yoga every day at 7 am" and presses **Confirm** | `/schedules`, `/agenda` and `/dashboard` show it; time and repeat text equal the Telegram text and the database |
| API-CHANGE | Pause, change one date, cancel, all in Telegram | The next answer of the API shows it. No cache on the server |
| API-PARTS | One routine, bill, study goal and reflection made in Telegram | Each summary equals the numbers of `/arogya`, `/bills`, `/progress`, `/reflect` |
| API-REMINDER | A reminder becomes due while the API is polled | Sent once; the API goes from `planned` to `sent` |
| API-READONLY | Worker stopped. Row digests of all `beta` and `adhyayan` tables, every path with good and bad parameters, POST/PUT/PATCH/DELETE on each, digests again | Equal. Only 405 for the methods |
| API-GRANTS | Login as the API role; call each function of the "never" list; write to a table | All refused; the list of grants is exactly the expected one |
| API-FAULTS | Stop PostgreSQL, start it; end the API during a request | 503, then 200 without a restart; the worker never restarts and misses no update |
| API-OFF | Every part off; database without authority | `enabled: false`, `not_ready` |
| API-LIMITS | 42 days, 43 days, 501 rows, midnight, lunar and Gregorian rules | As in the contract; `more` is true when cut |

**Digest with the worker stopped**, because the running worker writes by itself. Then once more with the worker running, looking only at proposals, schedules and the tables of the parts.

**One set of examples.** Each answer in API section 3 is a JSON file in `tests/fixtures/api-v1/`. V1 compares the view functions with them; V3 parses the same files in the app. A change on one side alone fails.

## 3. Clock and data

- **Invented data only**, also on the phone. Names like "Yoga", "Electricity", "Algebra". Every backend picks a random token and the release word `test-...`.
- **V1, V3, V4: fixed clock.** The view functions take `now`. The app gets a `java.time.Clock` from one place; tests use 2027-02-09 07:05 IST. No screen calls `now()` itself. Extra dates: midnight, Monday, 31 December, a phone in another time zone.
- **V2, V6: real clock.** PostgreSQL and the worker use the system time. Cases use dates relative to today and never compare with a fixed date. They do not start in the last ten minutes of an IST day.
- A frozen system clock exists only in the emulated guest of `adhika-future-date.py`. M11 does not need it.

## 4. Screenshots

**Choice: Roborazzi 1.85.0 on Robolectric 4.18.1**, inside the normal unit tests.

| Tool | Why, why not |
| --- | --- |
| Roborazzi | Same test can click, check and take the picture. But it is built with AGP 8.13.2, and its work on AGP 9 is [still](https://github.com/takahirom/roborazzi/pull/781) [open](https://github.com/takahirom/roborazzi/pull/1005) |
| [Google's screenshot testing](https://developer.android.com/studio/preview/compose-screenshot-testing-with-testsuites) | Experimental, engine `0.0.1-alpha16`, needs AGP 9.5, which Kotlin 2.5.0 does not list. The older plugin is no longer maintained. Previews only, no clicks |

**A1 proves it first**, with one screen: record, verify, change a colour, verify must fail. If its Gradle plugin does not work with AGP 9.4.1, keep the library and set its switch `roborazzi.test.verify` for the test process ourselves. Only `build.py` changes then.
If the library fails too, compare the picture of Compose's `captureToImage` with a small comparison of our own.

Rules:

- Robolectric runs with `sdk=36` and native graphics. The first run downloads Android 16 once (220 MB).
- Pictures are recorded **only on Windows**: letters look different on Linux. They are in `android/app/src/test/screenshots/`. `build.py record` copies them back to WSL; whoever commits looks at each changed picture.
- Each screen: light and dark. Dashboard and calendar also: font 200 %, width 320 dp, empty, offline, error. About 25 pictures, not more.
- These pictures show invented data, so they may be committed. Pictures from the phone never.

Labels, touch targets of 48 dp and reading order are checked in the same tests, with rules, not with pictures.

## 5. Offline cache

| Test | Layer |
| --- | --- |
| Answer saved, network off: same data with its "as of" time | V3, V6 |
| No cache and no network: one clear message, no empty day that looks free | V3, V4 |
| New answer replaces the old one whole; 401, 503 and broken JSON never delete it | V3 |
| A new day begins while offline: yesterday's answer is not shown as today | V3, V4 |
| App ended during a save: the old or the new answer, never half of one | V3, V5 |
| Another token or "forget this server": cache is empty | V3, V5 |
| Old app version reads an answer with unknown fields; new version finds an old cache | V3 |
| Cache and token are not in Android's backup, log or error text | V5 |

V3 uses a local fake server (`mockwebserver3`, in the same process).

## 6. From the phone to the database (V6)

```text
app on the phone   http://127.0.0.1:PORT
  → adb reverse tcp:PORT tcp:PORT      (USB or paired Wi-Fi)
  → Windows        127.0.0.1:PORT
  → WSL            127.0.0.1:PORT      test API → disposable PostgreSQL
```

| Link | Evidence |
| --- | --- |
| `adb reverse` opens a port on the phone that leads to the computer where the adb server runs, so to Windows | [adb manual](https://android.googlesource.com/platform/packages/modules/adb/+/refs/heads/main/docs/user/adb.1.md). Not tried: no phone yet |
| Windows `127.0.0.1` reaches a WSL service that listens only on `127.0.0.1` | [WSL settings](https://learn.microsoft.com/en-us/windows/wsl/wsl-config): `localhostForwarding`, on by default. **Measured:** HTTP 200 in 8 ms, and the WSL address itself refused. No firewall rule, no `0.0.0.0` |
| The API in a container (API section 4) | Docker Desktop opens the port on the Windows loopback. Package B3 checks it |
| Android allows plain HTTP to `127.0.0.1` | Blocked by default from Android 9 on, allowed for loopback again from Android 17 ([page](https://developer.android.com/privacy-and-security/security-config)). So the **debug** app permits exactly `127.0.0.1` in its network security file; the personal app does not |

**Steps**

1. `python -B -m tools.l2test.api_backend`, through `idle-run.sh`, starts database, worker, simulated Telegram and API, and adds a month of invented data through Telegram. It writes `port`, `token`, `release` and `control` to a private file and removes everything at its end, also after Ctrl+C or a kill. `--state full`, `parts-off` or `empty`; `--off bot,database,api`.
2. `e2e.py --backend FILE` asks `/v1/health` through Windows. It goes on only if the release is the random `test-...` word. Port 8787, the personal one, is always refused.
3. `adb reverse` for two ports: the API, and `control`, where a test asks for changes outside the phone: `api off`, `database off`, `bot off`, `confirm Schedule ...`. Port and token are arguments of the instrumentation.
4. Journeys (`androidTest/.../e2e/`): `ReadOnlyJourneyTest` with every screen, a wrong token, hidden amounts, offline and back, and a change from Telegram after pulling down; then `RestartTest` in a new process: what the phone kept, its log, and the deletion of the test token.
5. Always: stop the app, remove the forwarding, stop the backend, check that no container is left.

The same backend without a phone: `scripts/l2test.py --suite api-http` compares the answers over HTTP with the bot's own replies.

`am instrument` ends with 0 even when a test fails, so `e2e.py` reads its text: at least one test, and `OK`.

## 7. On the phone

- App id `app.dincharya.dev` only. Android needs a second package for the tests, `app.dincharya.dev.test`. The scripts read the id out of the APK before installing and refuse every other one.
- **Logs:** the last lines of our own process, nothing else. Titles, notes and the token never go to the log; a V5 test looks for the invented names and the token in it.
- **Pictures:** only while our app is in front, checked before and after. They contain the status bar, so they stay in `~/dincharya-android-out` (0700), never in Git.
- No test changes phone settings, clears other apps or needs a Google account.

## 8. Acceptance of M11

| # | Requirement | Test | Layer | Evidence |
| --- | --- | --- | --- | --- |
| 1 | The same revision builds the same working APK with one command | `build.py apk` from an empty `src` and again | V3 | Revision, SHA-256, size, time |
| 2 | Only the debug app is touched | `test_android_tools.py`: other ids refused before Windows is called; id read from the APK | V1, V5 | Test result; list of packages before and after |
| 3 | Telegram still works | API-FAULTS; suites m2, study, ux, language, lunar, companion, reliability, arogya, vittiya, chintan, cards, history, steps | V2 | `N/N passed` of each suite |
| 4 | Telegram texts are unchanged | Guards of the splits R1 to R6 | V1 | Test result |
| 5 | **The API cannot change data** | API-READONLY, API-GRANTS | V2 | Equal digests; list of grants |
| 6 | The app cannot either | The client knows only GET and the one question `POST /v1/ask`, which changes nothing; a test reads its interface | V3 | Test result |
| 7 | Both channels show the same | API-CROSSOVER, API-CHANGE, API-PARTS | V2, V6 | Case results |
| 8 | A reminder comes once, also while the app reads | API-REMINDER | V2 | One `sendMessage` |
| 9 | Without the token nothing is shown | 401 on every path; wrong token on the phone | V1, V6 | Case results |
| 10 | The service is not reachable from the network | Listening address; the WSL and the Wi-Fi address refuse | V2 | Test result |
| 11 | Dashboard and five parts | Navigation test, pictures | V4, V6 | About 25 pictures |
| 12 | Offline: last data with its time | Section 5 | V3, V5, V6 | Case results |
| 13 | Readable: 200 % font, dark, TalkBack | V4 rules; owner with TalkBack | V4, V8 | Pictures; owner's answer |
| 14 | An API fault never harms the bot | End API, database, container | V2, V7 | No missed update, no restart |
| 15 | Upgrade, failure, rollback, renewal | L3 stages | V7 | L3 report |
| 16 | No personal data in Git, logs, pictures | `check-safe-source.py`; log test; reading the diff | V1, V5 | Result |
| 17 | The owner can use it | Owner checks of the release page | V8 | `M11 … PASS` |

Not tested in M11: writes from the app, notifications, widgets, Tailscale. They belong to later milestones.
