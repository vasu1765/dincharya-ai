-- Run the frozen behavioral contract against the unified overlay. The Stage 1
-- catalogue gate still runs unchanged on its own pinned installation.
\ir ../experimental_stage1/contract/01_setup.sql
\ir ../experimental_stage1/contract/decisions/10_ordinary_decisions.sql
\ir ../experimental_stage1/contract/decisions/20_override_decisions.sql
\ir ../experimental_stage1/contract/decisions/30_withhold_fresh_review.sql
\ir ../experimental_stage1/contract/journal/10_intent_state_machine.sql
\ir ../experimental_stage1/contract/journal/20_force_sync_coverage.sql
\ir ../experimental_stage1/contract/gateway/10_canonical_digest.sql
\ir ../experimental_stage1/contract/privileges/10_effective.sql
\ir ../experimental_stage1/contract/99_teardown.sql
