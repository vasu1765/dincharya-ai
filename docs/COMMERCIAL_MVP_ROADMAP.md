# Commercial MVP roadmap — owner direction, 30 November 2026

**History.** Its milestone sequence is replaced by the [personal roadmap](PERSONAL_ROADMAP.md) (D33, 28 December 2026). The owner is the only user.

Milestone 2 engineering is complete under the revised owner scope. The
[closeout report](M2_CLOSEOUT_RESULTS.md) records adopted source, isolated
acceptance and approved deferrals. [Personal operational acceptance and
activation](M2_ATTENDED_RELEASE.md) are pending separate owner authorization.

## Product direction
Dincharya AI is a configurable, culturally rooted productivity and learning assistant. Initial commercial audience: adult students, exam aspirants, professionals and lifelong learners, including spiritual learners and diaspora. Bharatiya calendar and spiritual features are optional, not mandatory. Personal single-user installation and commercial MVP share domain engines but have separate acceptance and deployment authority. Validate demand with peer interviews and a small closed beta; prices and conversion assumptions are hypotheses.

## Milestones and exit criteria

| Milestone | Scope | Exit gate |
| --- | --- | --- |
| M1 | Infrastructure | Accepted personal development foundation; not commercial security certification. |
| M2 | Dincharya | Civil scheduling, reminders, generic ordinary lunar recurrence within qualified profiles, reusable local action/parameter parsing and explicit preferences. Engineering complete in the [revised exit scope](M2_REMAINING_GATES.md). Full festival automation and unsupported Kshaya are owner-deferred. Personal readiness remains separate. |
| M3 | Adhyayan | General-purpose personal learning: goals, topics, deadlines, resource references, calendar-integrated study plans, tutoring and quizzes through typed mocked model contracts, explicit progress and deterministic revision scheduling. Adult student, professional and optional spiritual journeys pass end-to-end fixtures. |
| M4 | Intelligence | Evaluate lightweight multilingual intent classification only if it improves local parsing; qualify real cloud models on integrated synthetic corpus, measure correctness, abstention, safety, local-resolution rate, latency and cost. Separate approval for paid calls and live personal processing. |
| M5 | Trust and configurability | Versioned per-user settings, authenticated tenant boundary and database isolation, negative cross-tenant tests, consent/data minimization, retention/export/deletion, per-user quotas, credential safety, independent encrypted restore and threat review. No external users before acceptance. |
| M6 | Integrated commercial MVP / closed beta | Dincharya + Adhyayan, qualified intelligence and M5 controls; controlled adult pilot, onboarding, support, reliability and user feedback; test willingness to pay before scaling. Public launch not authorized. |
| M7 | Arogya | Optional wellness, yoga, nutrition; separate health safety/privacy scope. |
| M8 | Atma-Chintan | Optional explicit private reflection and accountability; no passive tracking. |
| M9 | Vittiya | Optional owner-reviewed invoices and financial administration; separate financial privacy and approval scope. |
| M10 | Commercial expansion | Demand-driven interfaces, subscriptions, scalable operations and jurisdiction-specific compliance review before public launch. |

M7–M9 remain part of the personal vision but do not block M6. Sequence is planning, subject to evidence and explicit owner changes. Architectural tenant-awareness and privacy design start now, not after M4; actual multi-user rollout remains gated. Personal release upgrades can occur at separately approved checkpoints without waiting for M6.

## Adhyayan scope and limits
MVP: learning goals with time/deadline and skill level; topics and resource links; editable study plans; conflict-aware calendar integration and confirmation; concept explanations and practice questions; explicit user-reported completion and quiz results; deterministic spaced revision. AI teaching/quiz generation are mock-only until M4 qualification. Treat source material as untrusted data, distinguish sourced facts from generated explanation, and do not fabricate citations. Support academic, career, language and spiritual topics via common learning objects, not separate hardcoded engines. Next release candidates: uploaded document grounding, flashcards, exam preparation, certification paths and language practice. Future: voice and collaboration. Exclude institutional LMS, accredited credentials, official grading, guaranteed outcomes, human tutor marketplace, passive surveillance and unauthorized reproduction of copyrighted texts. Under-18 onboarding requires separate review and is outside initial commercial pilot. Detailed M3 schema and acceptance plan to be prepared after M2.

## Shared design constraints
- Deterministic-first: authenticate, exact commands/buttons, pending typed context, reliable local intent/slot extraction; one typed model fallback only when necessary and authorized. Recognize negation, ambiguity, dates/times/durations, civil/lunar rules, English/Hindi/Hinglish. No keyword-only write authorization. Example: scheduling yoga every Ekadashi at 6 AM for an hour should need zero model calls when resolved; observance preference and qualification still apply.
- Versioned user preferences: timezone/location, language, calendar convention/tradition, routines, reminders, enabled domains, learning preferences, consent, AI provider/budget and permitted autonomy. No hardcoded personal routines in shared logic; no assumption all users follow one tradition. Retain current Delhi-only qualified scope until expanded evidence.
- User-owned data separated from shared references; enforce identity/ownership at application and database boundaries. Plan tenant migration early, do not migrate live personal data without authorization. Encrypt transport/storage/backups, restrict secrets, minimize external model context, retain only necessary audit and aggregate usage records; no passive activity tracking. Telegram bot transport is not end-to-end encrypted; sensitive content needs separate channel/processing review.
- Development/CI mock-only, no external LLM calls, no credentials in development, no silent fallback. Benchmark Sarvam/OpenAI first when integrated core ready, additional providers only as needed. Real model processing, billing, production, main merges and deployments require existing explicit approvals.
- GitHub is shared source of truth. Codex and future OpenCode Go use same AGENTS.md, separate branches/worktrees, disposable fixtures, focused changed-path tests and independent review. Preserve accepted evidence. No simultaneous edits to same worktree. ChatGPT coordinates; owner approves releases. Additional subscription is a future intention, not a purchase or spend authorization.

## Next action

Use the attended personal release checklist when the owner authorizes the
session. Preserve the revised scientific and observance scope. Milestone 3
implementation requires a separate assignment.
