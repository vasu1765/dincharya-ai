# Dincharya AI

A private, culturally rooted daily-routine assistant operated through Telegram. Dincharya AI schedules civil and Bharatiya lunar (Tithi-based) events, sends reminders, detects conflicts and answers historical Panchang questions. Every change to your schedule is previewed and saved only after you confirm it.

> **Status (11 Dec 2026):** Milestone 2 engineering is complete under the revised owner scope. The attended production release is in progress and live acceptance is pending. See [Project status](docs/governance/PROJECT_STATUS.md).

## What it does today

- Civil scheduling: one-off, daily, weekly and annual events with optional durations; agenda and date queries.
- Lunar recurrence: monthly and annual Tithi rules (both Pakshas, Amanta/Purnimanta, supported Adhika) for the qualified Delhi profile.
- Historical Panchang lookups for Delhi, with a sunrise safety guard.
- Conflict disclosure and owner-reviewed conflict override (approve, skip, dismiss, pause, resume).
- Reminder offsets and preferences, silent rules, duplicate-safe delivery through a managed relay.
- Modify, pause, resume and cancel rules; an authenticated authority journal; encrypted backup and restore verification.

What it does **not** do yet is listed in [Limitations](docs/product/LIMITATIONS.md). This includes unattended operation, automatic maintenance, festival observance automation, locations beyond Delhi and real AI model processing.

## Where to start

| You are… | Read |
| --- | --- |
| **Product owner** | [Vision and scope](docs/product/VISION_AND_SCOPE.md) → [Project status](docs/governance/PROJECT_STATUS.md) → [Roadmap](docs/product/ROADMAP.md) → [Limitations](docs/product/LIMITATIONS.md) |
| **User** | [User guide and Telegram commands](docs/product/USER_GUIDE.md) |
| **New developer** | [Architecture](docs/engineering/ARCHITECTURE.md) → [Development setup](docs/engineering/DEVELOPMENT.md) → [Testing](docs/engineering/TESTING.md) → [Functional specification](docs/product/FUNCTIONAL_SPECIFICATION.md) → [CONTRIBUTING](CONTRIBUTING.md) |
| **Testing agent** | [Testing](docs/engineering/TESTING.md) → [Traceability](docs/governance/TRACEABILITY.md) → [Feedback register](docs/governance/M2_FEEDBACK_REGISTER.md) |
| **Operational maintainer** | [Deployment and runtime](docs/operations/DEPLOYMENT_AND_RUNTIME.md) → [Maintenance and recovery](docs/operations/MAINTENANCE_AND_RECOVERY.md) → [Release procedure](docs/operations/RELEASE_PROCEDURE.md) → [Troubleshooting](docs/operations/TROUBLESHOOTING.md) → [Script reference](docs/operations/SCRIPT_REFERENCE.md) |
| **AI agent** | [AGENTS.md](AGENTS.md) → [AI agent guide](docs/engineering/AI_AGENT_GUIDE.md) |

The full documentation map is in [docs/README.md](docs/README.md).

## Quick start (development, offline)

```bash
git worktree add -b development/<topic> ../dincharya-<topic> <base-sha>
cd ../dincharya-<topic>
python3 -m venv .venv && . .venv/bin/activate
pip install -r telegram-gateway/requirements-m2g.txt -r prototypes/panchang/requirements.txt
PYTHONPATH=.:tests python -B -m unittest discover -s tests -p 'test_*.py'
```

The authoritative gate and the separate Panchang and unified suites are described in [Testing](docs/engineering/TESTING.md). Development is **mock-only**: no real model credentials, no live Telegram traffic, and no access to the personal database or Docker resources without exact owner authorization ([Security and authority](docs/engineering/SECURITY_AND_AUTHORITY.md)).

## Repository layout

| Path | Contents |
| --- | --- |
| `dincharya/` | Application: Telegram daily runtime, parsers, scheduling, calendar integration, conflict override, launcher |
| `telegram-gateway/` | Telegram gateway and its pinned requirements |
| `database/` | Ordered migrations (personal, experimental/stage1, unified), pins and manifests |
| `prototypes/panchang/` | Panchang and astronomy engine and its evidence |
| `scripts/` | Operational, release and verification scripts ([reference](docs/operations/SCRIPT_REFERENCE.md)) |
| `tests/` | Offline, SQL and native integration tests |
| `ops/`, `compose.yaml`, `staging/` | Compose and operations configuration, laptop staging |
| `docs/` | Documentation: canonical folders plus historical evidence ([index](docs/README.md)) |

Full inventory: [Repository inventory](docs/governance/REPOSITORY_INVENTORY.md).

## Governance

The owner authorizes all releases, migrations, publications, live rollout and repository promotion. Engineering reviews are evidence only. See [Decision log](docs/governance/DECISION_LOG.md) and [Milestone acceptance](docs/governance/MILESTONE_ACCEPTANCE.md).
