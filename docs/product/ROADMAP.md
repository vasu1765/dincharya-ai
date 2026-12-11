# Roadmap and future milestones

Purpose: the approved future product roadmap, recovered from existing owner-approved sources. Nothing here adds milestone numbers, features or acceptance criteria beyond those sources.

Sources (authoritative): [COMMERCIAL_MVP_ROADMAP](../COMMERCIAL_MVP_ROADMAP.md), owner direction of 30 Nov 2026, the controlling sequence. Supporting: the "API-efficient milestones" table in the historical [ROADMAP](../ROADMAP.md#api-efficient-milestones), [M2_OWNER_EXIT_DECISIONS](../M2_OWNER_EXIT_DECISIONS.md), [M2_API_EFFICIENT](../M2_API_EFFICIENT.md), [DECISIONS D25](../DECISIONS.md).

> **Open owner question.** The director baseline of 4 Dec 2026 (unmerged PR #31) describes M6 commercial pilot and M10 expansion as outside the personal project, and M7–M9 as optional personal modules introduced one at a time. The commercial roadmap and the base `AGENTS.md` keep M6 in sequence. This page follows the commercial roadmap until the owner decides ([SOURCE_PRECEDENCE #2](../governance/SOURCE_PRECEDENCE.md#open-inconsistencies)).

## Current feature-first planning direction

Owner discussion on 11 Dec prioritizes core domain features over universal language intelligence. Retain Telegram; keep business services transport-independent without speculative refactoring. After M2 exit, plan M3 Adhyayan, then core Arogya, Atma-Chintan and Vittiya functionality before broad multilingual/model qualification. Narrow model-dependent functions may be separately authorized when intrinsically required. Reassess a standalone frontend after Adhyayan and core Arogya. Commercial beta and expansion are conditional, not current commitments; explicit owner scope resolution and formal milestone ordering remain pending. The original approved milestone identifiers and historical order below are preserved, not silently renumbered.

## Historical approved sequence

```mermaid
flowchart LR
  M1[M1 Infrastructure<br/>accepted] --> M2[M2 Dincharya<br/>release in progress]
  M2 --> M3[M3 Adhyayan]
  M3 --> M4[M4 Intelligence]
  M4 --> M5[M5 Trust and configurability]
  M5 --> M6[M6 Integrated MVP / closed beta]
  M6 --> M10[M10 Commercial expansion]
  M5 -.optional, does not block M6.-> M7[M7 Arogya]
  M5 -.-> M8[M8 Atma-Chintan]
  M5 -.-> M9[M9 Vittiya]
```

The sequence is planning, subject to evidence and explicit owner changes. M7–M9 are part of the personal vision but do not block M6. Personal release upgrades may happen at separately approved checkpoints without waiting for M6. Tenant-awareness and privacy design start now; actual multi-user rollout remains gated.

## Milestones and exit gates

| Milestone | Scope | Exit gate (verbatim intent of the approved source) |
| --- | --- | --- |
| **M1** Infrastructure | Personal development foundation | Accepted. Not a commercial security certification. |
| **M2** Dincharya | Civil scheduling, reminders, generic ordinary lunar recurrence in qualified profiles, reusable local action and parameter parsing, explicit preferences | Engineering complete under the revised exit scope; personal readiness is separate. See [MILESTONE_ACCEPTANCE](../governance/MILESTONE_ACCEPTANCE.md). |
| **M3** Adhyayan | General-purpose personal learning: goals, topics, deadlines, resource references, calendar-integrated study plans, tutoring and quizzes through typed **mocked** model contracts, explicit progress, deterministic revision scheduling | Adult student, professional and optional spiritual journeys pass end-to-end fixtures. |
| **M4** Intelligence | Evaluate lightweight multilingual intent classification only if it improves local parsing. Qualify real cloud models on an integrated synthetic corpus. | Measured correctness, abstention, safety, local-resolution rate, latency and cost. Separate approval for paid calls and live personal processing. |
| **M5** Trust and configurability | Versioned per-user settings, authenticated tenant boundary and database isolation, consent and data minimisation, retention/export/deletion, per-user quotas, credential safety, independent encrypted restore, threat review | Negative cross-tenant tests pass. No external users before acceptance. |
| **M6** Integrated commercial MVP / closed beta | Dincharya + Adhyayan, qualified intelligence and M5 controls; controlled adult pilot, onboarding, support, reliability, feedback | Willingness to pay tested before scaling. Public launch not authorized. |
| **M7** Arogya | Optional wellness, yoga, nutrition | Separate health safety and privacy scope. |
| **M8** Atma-Chintan | Optional explicit private reflection and accountability | No passive tracking. |
| **M9** Vittiya | Optional owner-reviewed invoices and financial administration | Separate financial privacy and approval scope. |
| **M10** Commercial expansion | Demand-driven interfaces, subscriptions, scalable operations | Jurisdiction-specific compliance review before public launch. |

## Domain detail from approved sources

### Dincharya (M2 and beyond)

Carried beyond M2, all explicitly deferred by the owner and not yet given a milestone number: religious observance automation, Mahadvadashi, Parana/Hari Vasara, other festival automation and unsupported Kshaya cases ([M2_OWNER_EXIT_DECISIONS](../M2_OWNER_EXIT_DECISIONS.md)); broader natural-language understanding (DW-NLP-01, partly in M4 scope); locations beyond Delhi, which need expanded evidence; automatic forecast refresh, which is not part of M2 ([M2_OPERATIONAL_RELEASE](../M2_OPERATIONAL_RELEASE.md)). D25 records a future WhatsApp interface as design-only.

### Adhyayan (M3)

MVP from the commercial roadmap: learning goals with time, deadline and skill level; topics and resource links; editable study plans; conflict-aware calendar integration with confirmation; concept explanations and practice questions; explicit user-reported completion and quiz results; deterministic spaced revision.

Constraints: AI teaching and quiz generation stay mock-only until M4 qualification. Source material is untrusted data. Sourced facts are kept distinct from generated explanation. No fabricated citations. Academic, career, language and spiritual topics share common learning objects rather than separate engines.

Next release candidates: uploaded-document grounding, flashcards, exam preparation, certification paths, language practice. Future: voice and collaboration.

Excluded: institutional LMS, accredited credentials, official grading, guaranteed outcomes, a human tutor marketplace, passive surveillance, unauthorized reproduction of copyrighted texts. Under-18 onboarding needs separate review and is outside the initial pilot.

**The detailed M3 schema and acceptance plan is to be prepared after M2.** No M3 implementation is authorized before M2 exit or an explicit owner scope change.

### Arogya, Atma-Chintan, Vittiya (M7–M9)

From the historical roadmap's API-efficient table, still consistent with the commercial roadmap:

| Domain | First deterministic contract | Later model evaluation |
| --- | --- | --- |
| Adhyayan | Owner-reviewed study blocks and due practice, integrated with the agenda | Multilingual topic and time interpretation, ambiguous next actions |
| Arogya | Reviewed wellness routines and opt-in reminders | Distinguishing routine requests from requests for diagnosis or treatment |
| Atma-Chintan | Explicit private reflection prompts and bounded opt-in records | Ambiguous reflection intent; privacy-preserving context selection |
| Vittiya | Owner-entered budgets and reviewed review-reminder templates | Correct intent across budgets, transfers and unsupported investment requests |

Each new domain reuses the same approval and gateway contracts and adds one orchestrator with mocked typed inputs. The measures are typed schema compliance, semantic and clarification accuracy, cross-domain rejection, latency, actual cost and the number of requests served without a model, all measured before paid execution is requested.

## Shared constraints for all future milestones

From [COMMERCIAL_MVP_ROADMAP](../COMMERCIAL_MVP_ROADMAP.md): deterministic-first parsing; versioned user preferences (timezone and location, language, calendar convention, routines, reminders, enabled domains, learning preferences, consent, AI provider and budget, permitted autonomy); user data separated from shared references; encryption of transport, storage and backups; minimal model context; no passive activity tracking; development and CI mock-only; GitHub as the shared source of truth; separate branches and worktrees; owner approval for releases.
