# Documentation index

Purpose: the map of Dincharya AI's documentation and the reading order for each audience.

The canonical documentation lives in five folders. Everything else directly under `docs/` is **historical**: milestone and cycle reports, designs, acceptance evidence, release packets and manifests. Historical files are kept in place, many because release manifests or tests pin them, and they are indexed in [history/ARCHIVE_INDEX.md](history/ARCHIVE_INDEX.md). When a historical document and a canonical one disagree, follow [source precedence](governance/SOURCE_PRECEDENCE.md).

## Reading order

| Audience | Read in this order |
| --- | --- |
| **Product owner** | [Project status](governance/PROJECT_STATUS.md) · [Vision and scope](product/VISION_AND_SCOPE.md) · [Roadmap](product/ROADMAP.md) · [Limitations](product/LIMITATIONS.md) · [Consolidation plan](governance/PR_BRANCH_CONSOLIDATION_PLAN.md) · [Decision log](governance/DECISION_LOG.md) |
| **New developer** | [README](../README.md) · [Architecture](engineering/ARCHITECTURE.md) · [Development](engineering/DEVELOPMENT.md) · [Testing](engineering/TESTING.md) · [Functional specification](product/FUNCTIONAL_SPECIFICATION.md) · [Database](engineering/DATABASE.md) · [CONTRIBUTING](../CONTRIBUTING.md) |
| **Testing agent** | [Testing](engineering/TESTING.md) · [Traceability](governance/TRACEABILITY.md) · [Feedback register](governance/M2_FEEDBACK_REGISTER.md) · relevant FS files |
| **Operational maintainer** | [Deployment and runtime](operations/DEPLOYMENT_AND_RUNTIME.md) · [Maintenance and recovery](operations/MAINTENANCE_AND_RECOVERY.md) · [Release procedure](operations/RELEASE_PROCEDURE.md) · [Troubleshooting](operations/TROUBLESHOOTING.md) · [Script reference](operations/SCRIPT_REFERENCE.md) |
| **Future AI agent** | [AGENTS.md](../AGENTS.md) · [Project status](governance/PROJECT_STATUS.md) · [AI agent guide](engineering/AI_AGENT_GUIDE.md) · then the developer list |

## Product — `product/`

| Document | Contents |
| --- | --- |
| [VISION_AND_SCOPE](product/VISION_AND_SCOPE.md) | Vision, audience, domains, principles, current scope |
| [FUNCTIONAL_SPECIFICATION](product/FUNCTIONAL_SPECIFICATION.md) | Index of functional areas FS-01–FS-20 (files in `product/functional/`) |
| [USER_GUIDE](product/USER_GUIDE.md) | How to use the bot; complete Telegram command reference |
| [LIMITATIONS](product/LIMITATIONS.md) | Current limitations, known defects, outstanding acceptance, deferred work |
| [ROADMAP](product/ROADMAP.md) | Approved future milestones M3–M10 and domains |
| [GLOSSARY](product/GLOSSARY.md) | Abbreviations, identifier prefixes, calendar terms, checkpoints |

## Engineering — `engineering/`

| Document | Contents |
| --- | --- |
| [ARCHITECTURE](engineering/ARCHITECTURE.md) | Components, responsibilities, runtime topology, process flows |
| [DATABASE](engineering/DATABASE.md) | Schemas, tables, functions, roles, migrations, ER diagrams |
| [INTERFACES](engineering/INTERFACES.md) | Telegram, model provider, SQL function, CLI, environment and file contracts |
| [SECURITY_AND_AUTHORITY](engineering/SECURITY_AND_AUTHORITY.md) | Threat model, authentication, binding, roles, journal, custody, protected operations |
| [DEVELOPMENT](engineering/DEVELOPMENT.md) | Environment setup, onboarding, worktree and branch conventions |
| [TESTING](engineering/TESTING.md) | Offline gate, native testing, changed-path validation, evidence levels |
| [AI_AGENT_GUIDE](engineering/AI_AGENT_GUIDE.md) | Agent roles, work packages, review policy, documentation duties |

## Operations — `operations/`

| Document | Contents |
| --- | --- |
| [DEPLOYMENT_AND_RUNTIME](operations/DEPLOYMENT_AND_RUNTIME.md) | Laptop-first deployment, startup and shutdown, supervision, VPS portability |
| [MAINTENANCE_AND_RECOVERY](operations/MAINTENANCE_AND_RECOVERY.md) | Maintenance, checkpoints, scrub, backup, restore, rollback |
| [RELEASE_PROCEDURE](operations/RELEASE_PROCEDURE.md) | Phase A rehearsal, Phase B attended release, approvals, abort criteria |
| [TROUBLESHOOTING](operations/TROUBLESHOOTING.md) | Symptom → cause → safe diagnostic → fix |
| [SCRIPT_REFERENCE](operations/SCRIPT_REFERENCE.md) | Every script: purpose, usage, authorization, side effects, category |
| [RELEASE_HELPER_PROPOSALS](operations/RELEASE_HELPER_PROPOSALS.md) | Proposed sanitized repository versions of local release-session helpers |

## Governance — `governance/`

| Document | Contents |
| --- | --- |
| [PROJECT_STATUS](governance/PROJECT_STATUS.md) | The single current status page |
| [M2_OPERATIONAL_EVIDENCE](governance/M2_OPERATIONAL_EVIDENCE.md) | Sanitized release, UAT and maintenance evidence; remaining gates |
| [MILESTONE_ACCEPTANCE](governance/MILESTONE_ACCEPTANCE.md) | Acceptance standard and M2 exit gates |
| [M2_FEEDBACK_REGISTER](governance/M2_FEEDBACK_REGISTER.md) | All 67 M2 feedback items with disposition and evidence |
| [TRACEABILITY](governance/TRACEABILITY.md) | Requirements → implementation → tests → evidence |
| [TECHNICAL_DEBT](governance/TECHNICAL_DEBT.md) | Accepted technical debt |
| [DECISION_LOG](governance/DECISION_LOG.md) | Owner and architectural decisions |
| [SOURCE_PRECEDENCE](governance/SOURCE_PRECEDENCE.md) | Which source wins; evidence levels; open inconsistencies |
| [PR_BRANCH_CONSOLIDATION_PLAN](governance/PR_BRANCH_CONSOLIDATION_PLAN.md) | PR and branch disposition; promotion sequence (proposal) |
| [REPOSITORY_INVENTORY](governance/REPOSITORY_INVENTORY.md) | Every area of the repository, migrations, tests, configuration, manifests |

## History — `history/`

| Document | Contents |
| --- | --- |
| [ARCHIVE_INDEX](history/ARCHIVE_INDEX.md) | Disposition of every historical document and evidence file, pinned files, how to retrieve old versions |

Component READMEs stay next to their code (for example `tests/README.md`, `database/migrations/README.md`, `telegram-gateway/README.md`, `prototypes/panchang/README.md`) and remain canonical for their component.
