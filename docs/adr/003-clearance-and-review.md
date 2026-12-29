# Clearance authenticity and review status

Local name clearance signs the exact public candidate, policy version, public artifact-set digest and pass decision with Ed25519. The private signing key and denylist stay outside the repository. The receipt excludes itself from that set; the release manifest binds both the receipt and each publication artifact. A copied pass field cannot authenticate a release.

Offline release-tag verification obtains the public trust registry from protected `origin/main:release/trusted-clearance-keys.json`, not from the candidate tag, and verifies the tag offline with `git show origin/main:release/trusted-clearance-keys.json > .build/trusted-clearance-keys.json && uv run --locked field-kit clearance verify release/release.json --trusted-keys .build/trusted-clearance-keys.json --tag <tag>`. The initial registry is empty, so release validation fails until the owner provisions an approved public key through the protected review path. Non-private verification never receives the private denylist or signing key. Local scanning accepts UTF-8 artifacts and manifest-bound licensed fonts under ADR 008; other binary kinds fail closed.

The fixed commit-status context is review/independent. The local status tool selects pb-commits-it explicitly, reads the current pull request head, and posts success only for a PASS review of that exact commit from the required family/model. A new head therefore needs a new review. `scripts/post-review-status.sh` continues to refuse `GITHUB_ACTIONS=true` execution. The API is tested with a recorded mock only.

The main ruleset requires a pull request, up-to-date status checks and the `review/independent` context, with no bypass actors and zero GitHub Actions contexts. It uses zero native approval-count requirements because the independent review is represented by that mandatory status, rather than requiring a second GitHub account. The review status is produced by the authorized local account; repository write access remains a trust boundary.

Release-tag creation, update and deletion begin locked, with no bypass actors. A human-approved release window must authorize tag creation through a separately reviewed ruleset change; this kit neither opens that window nor publishes artifacts. Offline release-tag verification must validate clearance against `origin/main:release/trusted-clearance-keys.json` before any later publishing step (`git show origin/main:release/trusted-clearance-keys.json > .build/trusted-clearance-keys.json && uv run --locked field-kit clearance verify release/release.json --trusted-keys .build/trusted-clearance-keys.json --tag <tag>`). The mock readback proves request/verification behavior, not that GitHub is enforcing an unapplied ruleset.

Release inventory is derived from the repository, not selected by the manifest:
all tracked files, non-ignored untracked files, and every file under `release/`.
Only the fixed `release/release.json` and `release/clearance.json` are excluded to
avoid self-hash cycles; the manifest separately hashes the signed receipt. Both
Python and Node reject any omitted, added, modified or symlinked publication file.
Ignored build caches are not publication artifacts. Stage generated downloads,
screenshots and other public outputs before issuing clearance, or put them under
`release/`; publish only this inventoried set. Only manifest-bound fonts have a reviewed binary projection (ADR 008); other
binary kinds continue to fail closed.

The receipt signs `release_id` (the exact version tag), candidate, policy v3 and
inventory digest. Tag validation requires the actual event tag as an independent
argument, rejecting reuse under another version. The manifest and receipt live at
fixed paths under the Git repository root; a release subdirectory cannot omit
README, UI copy, routes or fixtures elsewhere in the repository.

Required reviewer identity is configured only in owner-managed
`~/.config/field-deployment/review-policy.json`, with exactly the nonempty string
fields `reviewer_family` and `reviewer_model`. The policy must load successfully
before account or API operations. Duplicate keys, unknown fields, missing files
and malformed values fail closed. A successful receipt must match both configured
values and name a different builder family. No identity values are embedded in
source or test fixtures. Tests use synthetic identities. The public description is
`Independent review PASS on <sha7>` or its failing verdict equivalent; policy
contents never appear in a status or diagnostic.
