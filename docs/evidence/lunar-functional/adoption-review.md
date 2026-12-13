# OD-20 lunar fixture adoption review

**CHANGES_REQUIRED** for `c9c4da1f3b0350d05ab0083381afa8d0e598a224` on `22d4905`. The fixtures, independent review record, and both offline plans pass. One engineering-record correction is required.

The migrations row includes the two Gregorian upgrade fixtures in the shared 55-file count. The civil plan contains **55 schema migrations plus two civil-only upgrade fixtures**, for 57 SQL inputs. The lunar plan contains **the same 55 schema migrations followed by e0037**, for 56 SQL inputs. [Engineering record]($REPO/docs/M2_PANCHANG_CLOSURE_ENGINEERING.md:44)

- All 18 incident, forecast, overlap and guarded files match the independent regeneration byte for byte. All six annual files match the rehearsals. The guard and inventory match the approved originals. The index pins all 27 other fixture files.
- The authority record binds the three approved digests and references the original review accurately. All seven review copies match after the documented path substitutions.
- Both exact-candidate plans rendered with system Python 3.12.3. The unblocked 13-case lunar plan binds index `4626fefc80bb54136dd4f5c08ea29f3b68268e1b47f20029f636c9a5ad63f3a7` and ends with e0037. The civil plan retains 20 cases and omits e0037.

The review was offline. No native execution occurred. PAN-07 remains open for the owner, and the December 2023 displayed-tithi assertion remains a deferred minor finding.
