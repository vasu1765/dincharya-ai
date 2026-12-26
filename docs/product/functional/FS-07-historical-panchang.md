# FS-07 Historical and current Panchang reads

**Purpose:** read-only Delhi Tithi, Paksha and Masa answers for any date from 1900 to 2100, plus deriving an anniversary rule from a past event.

**Sources:** `dincharya/historical_panchang.py`, `dincharya/historical_intent.py`, `dincharya/daily_review.py` (`concise`, `historical_reply`), `dincharya/feedback_intent.py: panchang_question`, `dincharya/personal_history.py`, `dincharya/daily_observance.py`; `docs/M2H_CYCLE6_HISTORICAL.md`, `docs/CAL007_ANNUAL_EVIDENCE.md`, `docs/M2_COMPLETION_READINESS.md`.

**Highest evidence level: E3 Synthetic native** for the future-date and qualification gates (PAN-01, native attempt 3 `8cdd161` run 3). Historical astronomy reads are E2 with accepted reference fixtures (PAN-05); no E4/E5.

## Register mapping
| ID | Class | Note |
| --- | --- | --- |
| PAN-01 | R (E3) | future-tense and "which" phrasing |
| PAN-02 | R | read computation separated from write qualification |
| PAN-05 | R | event instant vs sunrise, month, ordinal preserved |
| PAN-06 | R (E2) | Delhi accepted in two-sentence anniversary |
| NLP-06 | R | this-Tithi context |
| PAN-08 | D | terminology |

## FS-07.1 Date and event-time questions
- **Requirement identifier:** FS-07.1
- **Purpose:** answer what the Tithi was or will be.
- **Supported commands and natural-language inputs:** `/panchang`, `/panchang 2027-03-20`, `/details <question>`, "What was the tithi in Delhi on 6 December 2023 at 7:30 AM?", "What is the tithi today", "tithi tomorrow", Hindi/Hinglish `आज की तिथि क्या है`, "kaunsi tithi"; follow-up "and at 9 PM".
- **Preconditions:** single Gregorian date, optional single clock; Delhi or no location.
- **Business rules:** Delhi (28.6139 N, 77.2090 E, Asia/Kolkata) only; UTC years 1900 to 2100; sunrise Tithi is withheld when a transition lies within the 300-second guard of either sunrise model; an event time inside a transition uncertainty interval is refused; ambiguous or non-existent local times refused; both Masa conventions shown, withheld when unsupported; `/details` adds computed transitions and provenance.
- **Step-by-step process flow:** `panchang_question` -> `calendar_request` (lookup) -> `HistoricalPanchang.read` -> `concise`/`display` -> reply and a 15-minute context (FS-02).
- **Transitions:** sets context only.
- **Approval:** none (read).
- **Expected outcomes:** lines for sunrise Tithi, Masa (Purnimanta and Amanta), event-time Tithi and transitions; Devanagari when the question is Devanagari.
- **Error handling:** "Use a single date such as 6 December 2023 or 2023-12-06.", "Give one verified location, Delhi or New Delhi.", "Give the local time without a sign.", "The pinned ephemeris covers UTC years 1900 through 2100.", "Sunrise tithi withheld: the transition is too close to sunrise."
- **Edge cases:** a withheld future date (for example 15 August 2027 repeated Tithi) is a safeguard result, not a failure.
- **Database impact:** none.
- **Implementation paths:** `HistoricalPanchang.read`, `historical_intent.extract`, `personal_history.lookup`.
- **Associated automated tests:** `tests/test_historical_panchang.py`, `tests/panchang/`, `tests/test_m2_feedback_regressions.py` (PanchangQuestions), `tests/test_unsupported_replies.py`.
- **Manual acceptance examples:** the two English questions above.
- **Known limitations:** other places rejected; no Hindu festival data; explanatory terminology absent.
- **Evidence level:** E2 reads, E3 gates.

## FS-07.2 Reviewed observance comparison
- **Requirement identifier:** FS-07.2
- **Purpose:** read-only table of reviewed Janmashtami dates.
- **Supported inputs:** `/observance janmashtami 2025` or `2026`.
- **Business rules:** fixed table (2025 Smarta and Vaishnava dates differ; 2026 same); other years: "Janmashtami dates need a reviewed Delhi observance source for that year." Cannot create a reminder.
- **Preconditions, process, transitions, approval:** none; static lookup.
- **Expected outcomes / errors:** list, or usage "Use /observance janmashtami 2025 or /observance janmashtami 2026."
- **Edge cases:** observance scheduling requests are withheld.
- **Database impact:** none. **Implementation:** `daily_observance.observance_reply`. **Tests:** `tests/test_observance_policy_gate.py`, `tests/test_ekadashi_policy.py`.
- **Manual acceptance:** `/observance janmashtami 2025`. **Limitations:** two years only; owner defers festival automation.
- **Evidence level:** E2.

## FS-07.3 Historical event to anniversary rule
- **Requirement identifier:** FS-07.3
- **Purpose:** derive a lunar anniversary from a past Delhi event.
- **Supported inputs:** "I was born on 6 December 2023 at 7:30 AM in Delhi. Remind me every year at 7 AM; Purnimanta; ordinary; review" (two sentences; event first, request second).
- **Preconditions:** event in the past with exact time (instant basis) or date (sunrise basis from `birth_basis` setting); one reminder time; each policy option once.
- **Business rules:** the event's Masa, Paksha, Tithi must be supported and unambiguous; instant vs sunrise basis is retained; a disagreeing `ordinary`/`adhika` is refused.
- **Process:** `anniversary_text` -> calendar lookup -> `lunar_preview` -> FS-06.4 approval.
- **Transitions/approval:** as FS-06. **Outcomes:** preview with `Source interpretation`.
- **Errors:** "The event's Māsa, Paksha or Tithi needs review.", "Give one earlier Delhi event time.", "Describe the historical event in one sentence, then request an annual reminder in the next."
- **Edge cases:** monthly via this route is refused.
- **Database impact:** `ui_draft_lunar`, `lunar_schedule`. **Implementation:** `historical_intent.anniversary_text`, `daily_live.message`, `lunar_preview`.
- **Tests:** `tests/test_historical_panchang.py`, `tests/test_cal007_anniversary.py`, `tests/test_m2_feedback_regressions.py`.
- **Manual acceptance:** as above with invented dates. **Limitations:** Delhi only. **Evidence level:** E2 (offline), E3 for the persistence in unified suite.

## Open inconsistencies
- The register says PAN-01 "reproduce future date lookup failure"; the readiness record reports it resolved but the specific cause of the 15 August 2027 withhold is a repeated Tithi per the forecast inventory, whereas the register says "root cause unknown".
