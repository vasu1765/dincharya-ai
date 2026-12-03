# Proposed Milestone 2 source disposition

**Owner disposition recorded.** See the [formal record](m2-integrated-owner-decisions.json)
and [closeout evidence](M2_CLOSEOUT_RESULTS.md). The original comparison
remains immutable. The proposal compares all 72 entries in the original
register at `77fe4c729511c21f27389eaf43ae7bffb445a8e6` against the integrated
engineering tree at `64b4c89e0fada345556ed38774e9f0fa600bdbd4`. All original
blob IDs and SHA-256 values matched. Sixty-seven paths are byte-identical and
five changed. The [comparison manifest](evidence/m2-source-disposition.json)
contains both revisions, every exact fingerprint and the proposed disposition.

- Original register SHA-256 `e6726382da971c814b3feae4ff454a83aed19b785598c22a5c1b7011f84740ab`.
- Proposal SHA-256 `fc2129393525c66eb62a0f1379ed1c458ea6e312f0037dfce50cb4541120885f`.
- The existing 20 approved artifact dispositions still verify for their earlier
  repository package `4f30e69fe7ea74fd128d650aac939bd4159c407d764068b229e989c0aa2552bd`.
  The newer disposition covers this integrated scope separately.

| Proposed scope | Disposition |
| --- | --- |
| 18 checked-in dependencies from the original register | Adopt the exact repository files for the daily operator and guarded Delhi calculations, including helpers imported from the attended modules. Five have changed since the original register. The current bytes govern this proposal. Use `database/personal` and the exact release checksum manifest as the daily schema register. |
| 51 previous development or acceptance artifacts | Preserve their bytes and evidence. Keep synthetic schemas, legacy and attended entry points, test fixtures and historical physical evidence within their accepted scopes. The manifest's import review is conservative about conditionally imported helpers. |
| Default Compose and the original personal-beta schema draft | Exclude from release activation. `ops/daily-compose.yaml` and the ordered `database/personal/` migrations are the identified repository replacements, subject to exact final promotion and custody review. |
| Repository-owned n8n relay | Submit for exact inactive workflow review. The [native template](../workflows/m2g-lunar-acceptance.json) was reconstructed from repository-owned requirements. It has a Webhook and HTTP Request with a signed envelope and header. The daily renderer changes its internal endpoint and display name. The inactive rendered bytes hash to `a8eaa133fcfdafd2bea1c5e567f39fa230a822e5eabc7f6081539972f71600da`. |
| Historical and private source | Preserve repository evidence for four current workflow identities, their distinct published versions, 94 historical versions and seven Code bodies. Exclude raw workflow exports, Code execution, private state, backups, credentials and existing runtime databases. No protected source was opened for this proposal. |

Excluding private history removes any claim of reproducing private workflow
behavior, identity, credentials or state. The repository daily dispatcher does
require its own signed relay, accepted dependency/image pins and scoped database
roles. The direct and signed paths share authorization and receipt safeguards.
Nothing in the repository-owned input requires a private historical workflow to
be reproduced. Keep the requested operational destination and exact currently
approved data migration scope explicit at promotion review.

The owner decision references the manifest digest and named release scope.
Before promotion, pin the final tested revision and release manifest, verify
native n8n version and image, keep rendered workflow inactive through review, and
check the exact internal listener, signature enforcement, credential binding,
workflow state, bounded logging and one operator/worker. Qualify any changed relay
behavior separately from prior synthetic evidence. Use the [existing decision
record procedure](M2B_SOURCE_ADOPTION.md). No relay was deployed or run here.
