# Qualified lunar functional acceptance

The [mandatory manifest](lunar-functional-manifest.json) and the [engineering record](../../../docs/M2_PANCHANG_CLOSURE_ENGINEERING.md) cover Level 1 under OD-22. The same launcher pins the daemon, images, clean Git tree, migration bytes, child cases, calendar sources, and reviewed fixture index. The child uses the actual signed dispatcher, scoped grant and publication APIs, a disposable PostgreSQL socket and an independent SQL/journal/receipt oracle. No external transport is involved. All fixture rule interactions are automated.

The fixed PAN incident clocks and independent day expectations belong to this exact fixture pack. The disposable database clock must fall on an IST date from 12 through 19 December 2026 for the frozen pack. The unadopted successor pack in [LUNAR-SUCCESSOR-01](../../../docs/evidence/l1l2/LUNAR-SUCCESSOR-01.md) requires 21 December 2026 through 2 January 2027. The launcher and case oracle require that this window be refreshed and reviewed if it passes before authorization. The indexed forecast and annual profiles retain their own fixed half-open bounds. A complete plan requires the approved fixture index and exact OD-09 authorization before execution. The 20-case civil acceptance used 55 migrations. The current 22-case civil plan and the lunar and worker plans share the 56-migration sequence. [Civil manifest v2](civil-functional-manifest-v2.json) · [I-1 template pins and historical evidence](../../../docs/evidence/l1l2/I1-handoff.md)

## Adopted fixture status

The independently reviewed fixture pack is adopted at `tools/uat/isolated/fixtures/lunar/` with index `4626fefc80bb54136dd4f5c08ea29f3b68268e1b47f20029f636c9a5ad63f3a7`. The authority record is [review-pins.json](../../../docs/evidence/lunar-functional/review-pins.json). The lunar plan renders unblocked. Execution still requires exact OD-09 authorization and must begin before 20 Dec 2026 00:00 IST.

## Provisioning request

Supply one new, dedicated absolute mode-0700 directory containing only the public DE440s file and a `wheels` subdirectory containing these six exact wheels. Send the test-only directory path. If already available, supply the approved incident inventory SHA-256 and its sanitized 120-entry hash list, and the existing sanitized CP6 final outcome with counts, effective coverage and receipt digest. Each of these receipts can be supplied independently. Personal paths, records and credentials are outside this request. [Canonical pins and JPL source](../../../prototypes/panchang/ephemeris.json)

| Public artifact | SHA-256 |
| --- | --- |
| JPL `de440s.bsp` (32,726,016 bytes) | `c1c7feeab882263fc493a9d5a5b2ddd71b54826cdf65d8d17a76126b260a49f2` |
| `certifi-2025.10.5-py3-none-any.whl` | `0f212c2744a9bb6de0c56639a6f68afe01ecd92d91f14ae897c4fe7bbeeef0de` |
| `jplephem-2.23-py3-none-any.whl` | `66110814810b0b30213bdd058a85a41bedbc030bb8a365c85088674fe02546cf` |
| `numpy-2.3.4-cp312-cp312-manylinux_2_27_x86_64.manylinux_2_28_x86_64.whl` | `4121c5beb58a7f9e6dfdee612cb24f4df5cd4db6e8261d7f4d7450a997a65d6a` |
| `sgp4-2.25-cp312-cp312-manylinux_2_5_x86_64.manylinux1_x86_64.manylinux_2_17_x86_64.manylinux2014_x86_64.whl` | `911460477f1c52dcda2b3eb20538435b89b0a43668bcb5edd1e7700b7a1a0225` |
| `skyfield-1.55-py3-none-any.whl` | `9f98964855067460c94aa81a337194136f4a97a62ba8bbbfac1b8556f2b66ad4` |
| `pyerfa-2.0.1.5-cp39-abi3-manylinux_2_17_x86_64.manylinux2014_x86_64.whl` | `0e43c7194e3242083f2350b46c09fd4bf8ba1bcc0ebd1460b98fc47fe2389906` |

Use the official [JPL kernel](https://ssd.jpl.nasa.gov/ftp/eph/planets/bsp/de440s.bsp) and the matching file from each upstream release. [certifi](https://pypi.org/project/certifi/2025.10.5/#files) · [jplephem](https://pypi.org/project/jplephem/2.23/#files) · [numpy](https://pypi.org/project/numpy/2.3.4/#files) · [sgp4](https://pypi.org/project/sgp4/2.25/#files) · [skyfield](https://pypi.org/project/skyfield/1.55/#files) · [pyerfa](https://pypi.org/project/pyerfa/2.0.1.5/#files)

After provisioning, the engineering runner can verify public bytes and use the already reviewed Python 3.12 astronomy interpreter. Paths must be absolute. The scratch subdirectories must be absent.

```bash
umask 077
fixture_root=$(mktemp -d /tmp/dincharya-lunar-fixture.XXXXXXXX)
export PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=. OPENBLAS_NUM_THREADS=1
"$astro_python" -B tests/prepare_lunar_functional_fixtures.py --verify-assets "$asset_root"
"$astro_python" -B tests/calendar_publication_inventory.py "$fixture_root/incident" "$asset_root/de440s.bsp" "$asset_root/wheels" 2026-12-04 2027-03-16
"$astro_python" -B tests/calendar_publication_inventory.py "$fixture_root/forecast" "$asset_root/de440s.bsp" "$asset_root/wheels" 2027-03-16 2028-01-01
"$astro_python" -B tests/prepare_lunar_functional_fixtures.py --prepare-overlap "$asset_root" "$fixture_root/overlap-review"
```

Compare all 120 forecast files with the checked-in inventory. Obtain independent review of all 120 incident files if the already approved digest is unavailable. The approved incident input is a JSON map from each artifact name to its lowercase SHA-256. The separate guarded expectation is a JSON object with `basename`, ISO `anchor`, and all ISO `selected` date strings. Its profile must come from the pinned forecast inventory and be distinct from the other mandatory profiles. An independent engineer records the guard expectation from the reviewed calculation and any applicable historical or publisher diagnostics before packaging. Forecast publisher comparisons remain optional. The preparation command also checks the historical answers and the separate annual rehearsal pins.

Adopt the independent evidence in `docs/evidence/lunar-functional/review-pins.json`. The version-one record has `version`, `incident_inventory_sha256`, `guard_expectation_sha256`, `overlap_qualification_sha256`, and the exact review evidence references `incident_review`, `guard_review` and `overlap_review`. Generation never writes this authority record. Fixture preparation and plan rendering require it separately from the generated index.

```bash
"$astro_python" -B tests/prepare_lunar_functional_fixtures.py "$asset_root" \
  "$fixture_root/incident" "$fixture_root/forecast" "$approved_incident_json" \
  "$reviewed_guard_json" "$fixture_root/review-candidate"
```

After independent fixture review, adopt only the verified fixture candidate at `tools/uat/isolated/fixtures/lunar/` in a new candidate revision. The package contains public calculations and digests. Render the two detached plans with the exact candidate SHA.

```bash
python3 -B -m tools.uat.isolated plan --plan-mode civil-functional --candidate "$candidate"
python3 -B -m tools.uat.isolated plan --plan-mode lunar-functional --candidate "$candidate"
```

The lunar plan with an absent fixture index is explicitly blocked. A matching approval digest cannot authorize that state. The runner carries no authority to perform production publication, delivery, Telegram or personal operations.
