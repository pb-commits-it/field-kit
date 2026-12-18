# Clearance authenticity and review status

Local name clearance signs the exact public candidate, policy version, public artifact-set digest and pass decision with Ed25519. The private signing key and denylist stay outside the repository. The receipt excludes itself from that set; the release manifest binds both the receipt and each publication artifact. A copied pass field cannot authenticate a release.

Tag CI obtains the public trust registry from protected main, not from the candidate tag. The initial registry is empty, so release validation fails until the owner provisions an approved public key through the protected review path. CI never receives the private denylist or signing key. Current local scanning accepts UTF-8 publication artifacts; binary assets need a separately reviewed projection/clearance extension and fail closed today.

The fixed commit-status context is review/cross-family. The local status tool selects pb-commits-it explicitly, reads the current pull request head, and posts success only for a PASS review of that exact commit from the required family/model. A new head therefore needs a new review. It refuses CI execution. The API is tested with a recorded mock only.

The main ruleset requires a pull request, up-to-date status checks and the review context, with no bypass actors. It uses zero native approval-count requirements because the independent review is represented by that mandatory status, rather than requiring a second GitHub account. Actions checks are bound to their trusted application ID where supported. The review status is produced by the authorized local account; repository write access remains a trust boundary.

Release-tag creation, update and deletion begin locked, with no bypass actors. A human-approved release window must authorize tag creation through a separately reviewed ruleset change; this kit neither opens that window nor publishes artifacts. Tag CI must validate clearance before any later publishing job. The mock readback proves request/verification behavior, not that GitHub is enforcing an unapplied ruleset.
