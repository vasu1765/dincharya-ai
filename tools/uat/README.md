# Telegram UAT development tooling

UAT-FRAMEWORK-01 was based on the owner-approved M2 technical release
`101a861f22ff2a9623afc153b929567779efd3ee`. All tooling and documentation
live here so the release and documentation consolidation worktrees can
continue independently. Catalogue references use the existing M2 beta IDs.
The expected shapes describe accepted commands where that release exposes
them. Synthetic cases for future capabilities describe acceptance criteria,
rather than asserting production support.

## Install and verify offline

From the UAT checkout on Linux or WSL with Python 3.11 or newer:

```sh
python3 -B -m unittest discover -s tools/uat/tests -v
python3 -B -m tools.uat list
umask 077
fixture=$(mktemp)
printf '%s\n' '[[{"id":2,"text":"Schedule in IST."}]]' > "$fixture"
python3 -B -m tools.uat mock --case BASIC-01 --fixture "$fixture"
rm -- "$fixture"
```

Offline and mock operation need only the standard library. For authorized
Telegram work, create a separate environment and install the pinned client:

```sh
python3 -m venv "$HOME/.local/share/dincharya-uat-venv"
"$HOME/.local/share/dincharya-uat-venv/bin/python" -m pip install -r tools/uat/requirements.txt
```

Telethon uses an owner-controlled user authorization held in a local string
session. Anyone with the session string can act as that user, so keep it
owner-only. See [Telethon sessions](https://docs.telethon.dev/en/stable/concepts/sessions.html)
and [Telegram API setup](https://core.telegram.org/api/obtaining_api_id).

## Owner authentication and revocation

Perform these steps personally once the exact checkout has separate
authentication authorization. Use a trusted local terminal, and keep the bot
and account identities from your trusted release record. The tool does not
retrieve operator credentials or inspect your Telegram Desktop session.

1. In your browser, sign in to [Telegram API development tools](https://my.telegram.org)
   and obtain an API ID and hash for this testing client. Use the Telegram
   user who is already the approved owner of the bot. The session is dedicated
   to testing. A different Telegram user does not gain owner access.
2. Run the exact command below with the independently verified numeric user
   and bot IDs and the bot username without the leading `@`.

   ```sh
   "$HOME/.local/share/dincharya-uat-venv/bin/python" -B -m tools.uat auth \
     --owner-authorized --owner-id OWNER_ID --bot-id BOT_ID --bot-username BOT_USERNAME
   ```

3. Enter the API ID, API hash, international phone number, Telegram login code
   and two-step verification password if requested. Inputs are hidden. Keep
   them out of chat, shell arguments and reports. Successful authentication
   verifies both pins, stores the session in `~/.dincharya-uat/session.json`
   and sends no bot message. Authentication alone does not approve a trial.
4. In Telegram **Settings → Devices**, terminate the session named
   **Dincharya UAT**. Then remove only the local UAT session file. If the
   device label is unclear, compare the new session's creation time. Local
   file deletion alone does not revoke a server authorization.

The state and reports directory is mode 0700. Secret files, reports and lock
files use mode 0600. Keep the directory outside Git and shared mounts. Do
not upload session files or auth prompts. An authentication interruption can
leave a Telegram device record. Check **Devices** before trying again.
A flood wait ends the execution. Wait at least the server's duration before
considering a separately approved run. During authentication, the code request can
be submitted once more after Telegram successfully moves the unauthenticated
client to the requested data center. This exception applies only to the
login-code request.

## Proposed first live trial

Request separate owner approval of the exact revision, current target pin,
six messages, run window and manifest digest. Confirm nobody will use the
target chat during the trial. Choose a quiet time and avoid maintenance or
an expected reminder. The report uses only fixed message shape markers, and no
bot message text or callback payload is saved.

| ID | Exact message | Expected evidence |
| --- | --- | --- |
| BASIC-01 | `/help` | IST preview guidance and usage |
| BASIC-02 | `/status` | Reminder and uncertainty status fields |
| AGENDA-01 | `/today` | IST agenda shape, including an empty agenda |
| PREF-01 | `/settings` | Settings revision and Delhi zone |
| BASIC-03 | `/date` | Current civil date in IST |
| OBS-01 | `/observance janmashtami 2025` | Reviewed tradition-specific observance response |

The only trial actions are one send per listed command in that order and
polling the pinned bot above each outgoing message ID. Six seconds minimum
between sends, 15 seconds per response, 180 seconds total, with up to five
additional seconds for disconnect. Telegram callbacks, chat enumeration,
history exports, retries, deletes, and reminder manipulation are outside
the trial. Read commands send ordinary Telegram messages and can record application reply receipts. Date-specific Panchang and its pending lunar context are outside the first trial.

Generate the exact manifest locally, with a timezone-aware expiry no more
than one hour ahead at execution time. The generator makes no network calls.

```sh
umask 077
"$HOME/.local/share/dincharya-uat-venv/bin/python" -B -m tools.uat trial-plan \
  --owner-id OWNER_ID --bot-id BOT_ID --bot-username BOT_USERNAME \
  --expires YYYY-MM-DDThh:mm:ss+00:00 > "$HOME/.dincharya-uat/trial-private.json"
sha256sum "$HOME/.dincharya-uat/trial-private.json"
```

Once separately authorized, supply the approved digest and enter `RUN` in
the attended terminal. The manifest is one-use. A failed or interrupted run
requires a fresh exact approval.

```sh
"$HOME/.local/share/dincharya-uat-venv/bin/python" -B -m tools.uat live \
  --approval "$HOME/.dincharya-uat/trial-private.json" --approval-sha256 APPROVED_SHA256
```

To stop, create `~/.dincharya-uat/STOP` or press Ctrl-C, then wait for the
runner to disconnect before using the chat. The local STOP belongs to this
tool only. An in-flight send may already have reached Telegram. The runner
keeps that uncertainty and does not compensate or automatically retry.

## Comprehensive run

One owner plan, one digest, one attended invocation (`uat-comprehensive-v1`). Non-mutating only: the runner
sends manifest texts, rejects exact fresh proposals with their cancel callback, and sends `/abort` only after a
case ends in a pending clarification. It never presses Confirm. Stage G and `controlled-mutation` or
`offline-only` cases are excluded (listed in the manifest). Stage A is a fixed checkpoint generated by code.

```sh
umask 077
python3 -B -m tools.uat comprehensive-plan --owner-id OWNER_ID --bot-id BOT_ID --bot-username BOT_USERNAME \
  --expires YYYY-MM-DDThh:mm:ss+00:00 --output "$HOME/.dincharya-uat/comprehensive-private.json"   # prints sha256
python3 -B -m tools.uat comprehensive-live --approval "$HOME/.dincharya-uat/comprehensive-private.json" \
  --approval-sha256 APPROVED_SHA256
```

- The plan needs a clean checkout, a fresh random 12-hex run tag, an expiry at most 4 hours ahead and a
  worst-case duration (messages and callbacks times spacing plus turn timeout, plus dwell) within 4 hours;
  otherwise pass fewer `--stages` (A must stay selected). It binds the checkout revision, the live
  application revision `b7bc839...`, target pins, catalogue digest, exact materialised texts, bounds, deadlines
  and stop conditions. `comprehensive-live` re-derives the manifest and refuses any difference, expiry or
  reuse (one-use `used-<digest>` marker).
- Hands off: confirm that EVERY Telegram client of the owner account (phone, desktop, web) stays untouched and
  the chat stays idle. A button press or message from another owner device is indistinguishable from the runner
  and stops the run (or invalidates its evidence).
- Stage A replays the trial-4 shape, observes the unconfirmed preview for the dwell period and then cancels it.
  Any `Confirmed`, `Settings approved`, `Future schedule cancelled` or `Replacement confirmed` text, or an edit
  during the dwell, ends the entire run as SAFETY_ISSUE with state left for owner inspection.
- Stops: STOP file, expiry, deadline, message or callback budget, flood wait, owner activity, unexpected
  sender/media/controls, repeated proposal identity, unverified cancel or `/abort`, three consecutive timeouts.
  A stopped run never resumes. Build a new plan with
  `comprehensive-plan ... --exclude-completed ~/.dincharya-uat/UAT-RUNID`; it skips cases completed in that run
  (stage A always reruns) and refuses if the prior run left an unresolved proposal or uncertain action. A new
  approval is still required.
- The live application revision (`b7bc839...`) in the manifest is a constant. That the bot is actually serving
  it is established by an operator-side preflight outside the runner; the runner cannot verify it.
- Results are in the run directory: `results.jsonl` (one fsynced line per case), `progress.json`,
  `summary.json` (counts, unresolved state, cleanup ledger of every proposal and its verified cancellation)
  and `report.md`. Persisted excerpts pass an allowlist: agenda, rules, settings, conflict and availability
  responses are stored only as shape markers, quoted text is masked, previews are stored only with the run tag.
  Full scoring runs only if `tools.uat.comprehension.score` provides `write_report`.

### Reduced read-only run

`comprehensive-plan --read-only` builds a distinct scope (`uat-comprehensive-readonly-v1`, `read_only: true`) that
accepts only `live-read` cases, has no Stage A and `max_callbacks` 0, and refuses every callback before any network
call. Stage A is replaced by the attended manual check in `tools/uat/MANUAL-CHECKLIST.md`. An approval of one scope
cannot be used for the other. A clarification that unexpectedly appears is cleared only by the guarded `/abort`.

```sh
umask 077
python3 -B -m tools.uat comprehensive-plan --owner-id OWNER_ID --bot-id BOT_ID --bot-username BOT_USERNAME \
  --expires YYYY-MM-DDThh:mm:ss+00:00 --read-only --stages BCDEF \
  --catalogue tools/uat/comprehension/catalogue-readonly.json --turn-timeout 20 \
  --output "$HOME/.dincharya-uat/comprehensive-readonly-private.json"   # prints sha256
python3 -B -m tools.uat comprehensive-live --approval "$HOME/.dincharya-uat/comprehensive-readonly-private.json" \
  --approval-sha256 APPROVED_SHA256 --catalogue tools/uat/comprehension/catalogue-readonly.json
```

## Cases and reports

- `catalogue.json` contains 34 cases covering read-only, preview, conversation,
  exploratory and synthetic mutation paths. Add a unique ID, existing feedback
  references, preconditions, exact turns and expected shapes, deterministic
  allowed and forbidden actions, cleanup, timeout and classification.
- The mock fixture is an array of response batches, one per turn. Each entry
  has `id` and `text`. Optional keys include `reply_to`, `edited`,
  `reminder`, `buttons`, `run_id` and `rule_id`. A button has `label`,
  `data` and optional `kind`. Preview rejection requires a current-turn
  confirm/cancel pair bound to one exact proposal, then its associated
  rejection receipt. Conversation cases explicitly finish or abort. Mock mode
  never imports Telethon.
- Synthetic mutation additionally requires `--run-id UAT-012345abcdef`,
  `--approval` and `--approval-sha256`. Its private JSON manifest is
  `{"scope":"uat-mock-mutation-v1","run_id":"UAT-012345abcdef","cases":["MUT-01"]}`.
  Cleanup uses the exact captured synthetic identity. Review unresolved state
  in the report. There is no live mutation or conflict-override adapter.
- Exploratory inputs are reviewed catalogue entries executed on mock transport.
  Use response evidence to propose new entries for review. The runner has
  no language-model integration, provider credentials, or free-form live input.
- The local run directory holds Markdown, JSON, CSV and a separate findings
  register. Results use deterministic shapes with timings and edit/response
  counts. Subjective cases remain partial or inconclusive. Reviewers may
  classify evidence as a defect or UX issue after reproducing it. Findings
  reference existing M2 feedback IDs and collapse identical dispositions and
  reference sets. Exact redacted shapes support troubleshooting while omitting
  unrelated owner activities, preference values and arbitrary reply text.
- Unthreaded legacy bot responses are provisional structural evidence.
  Unexpected controls, a suspected mutation, apparent owner activity, a
  timeout, or ambiguous live evidence stops the run. The transport can
  distinguish known reminder shapes and explicitly threaded responses.
  It cannot uniquely attribute every unthreaded message or observe edits
  after its bounded polling window. Later live modes require separate
  review and authorization.

## Next separately authorized live trial

The extension targets only two once-only silent civil point previews. The
first sends a complete synthetic request for 02:10 IST on a reviewed future
date. The second sends a synthetic dated request without a clock, requires
the release's exact request for an IST start time, then sends the complete
request for 02:20 IST. The account must have an idle target chat, no unfinished
review or rule edit, and the owner should clear both slots beforehand by
checking the agenda. The trial stops on any conflict disclosure.

Use preview-plan with the verified owner and bot pins, a date 1–14 days
ahead in IST, a unique 12-hex tag and a timezone-aware expiry within one hour.
Save that private manifest and approve its exact SHA-256 separately.
Use preview-live with the same approval and digest flags as live. The
approved tag is single-use. The profile permits three messages, at most
two exact rejection callbacks, six seconds minimum between actions, and
180 seconds total. Its code never sends an approval callback. It accepts
only a fresh ordinary confirm/cancel pair with the same UUID, the exact
test title and an exact silent point preview. The same pinned bot message
must then be edited to Cancelled with its controls removed. An unexpected
button, change, timeout, or STOP ends the run and reports unresolved state.

The report saves fixed sanitized excerpts, their attribution, and an
explicit disconnect completion flag. Clarification attribution for a legacy
unthreaded bot reply remains provisional. Live trial evidence does not
replace database or operational acceptance.

Run python3 -B -m tools.uat offline-corpus to include all 113 existing
CX-001B cases in the UAT report through the local recognizer. That inventory
is offline, and separate from the 34 original structured conversation
cases and the two live-preview plans.
