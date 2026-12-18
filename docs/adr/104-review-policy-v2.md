# 104 — Multi-reviewer local review policy (v2) with unchanged v1 compatibility

Status: owner direction recorded 2026-12-18.

ADR 003 defines `review/independent` and specifies that required reviewer
identity is configured exclusively in owner-managed
`~/.config/field-deployment/review-policy.json` outside the repository, loaded
before account selection or API calls, and validated with closed key sets and
synthetic test identities only.

When concurrent standalone repositories use distinct builder and reviewer
families simultaneously, a single `{reviewer_family, reviewer_model}` pair
cannot authorize both directions without rewriting the owner policy file between
pull requests. `scripts/github_controls.py` therefore accepts **Policy v2**
alongside the existing **Policy v1** format:

1. **Policy v2 schema:**
   ```json
   {
     "version": 2,
     "reviewers": [
       {"family": "family-b", "model": "model-x"},
       {"family": "family-c", "model": "model-y"}
     ]
   }
   ```
   - Root keys must be `{ "version", "reviewers" }` with integer `version == 2`
     (booleans, floats, strings, and other integers fail closed).
   - `reviewers` must be a non-empty JSON array of objects, each having the
     closed key set `{ "family", "model" }` with non-empty trimmed printable
     ASCII string values. Multiple distinct models under the same family are permitted
     when their `family` casing matches, while duplicate `(family, model)`
     entries (case-insensitively), inconsistent family casing, empty arrays,
     unknown keys, non-standard JSON constants, and duplicate JSON object keys
     at any depth fail closed before any account or API call.
2. **Policy v1 compatibility:**
   - The existing `{ "reviewer_family": "...", "reviewer_model": "..." }` root
     key set remains accepted unchanged and maps to a single-element reviewer
     allowlist. Mixing v1 and v2 keys fails closed.
3. **Distinct builder family rule:**
   - A `field.review.v1` receipt passes local policy only when
     `(reviewer_family, reviewer_model)` is an exact member of the configured
     allowlist **and** `builder_family` is a clean non-empty printable ASCII
     string whose case-folded value differs from `reviewer_family`. Duplicate
     JSON keys or non-object values in the review receipt also fail closed
     before any API call.
   - No real identity values are embedded in source, documentation, or tests;
     policy contents never appear in commit statuses or diagnostics.
