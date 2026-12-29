# 009 — External policy and scoped content checks

Owner-controlled attribution and setup term lists live outside the repository at
`~/.config/field-deployment/attribution-terms.txt` and `setup-terms.txt`. They use the
same normalized content matching as the private name checker: token and phrase
boundaries without fuzzy matching. Policies must exist and contain usable terms.
The checker never prints terms, matches or policy digests. Tests use fictional
terms; non-private history checks (`scripts/guardrails.py history` without `--private`) never read these lists.

Local message and ref checks use the attribution list. Non-private history checks enforce generic
co-author trailers and attribution lines beginning with the generated-with/by
forms, without a list of names. Original message bytes are checked even if a
preceding configured hook rewrites the message. Failure from that hook propagates.

Each adopting repository records its current commit in
`.field/setup-baseline.json`, with schema `field.setup-baseline.v1`. The installer
creates it once and never copies the kit's baseline to a consumer. An unborn
repository uses the all-zero commit value. Stage the baseline with the adoption
change. Existing history must remain available locally for ancestry checks.
A committed baseline is immutable: changed, missing, duplicate-key, symlinked or
non-ancestor baseline data fails. Initial bootstrap roots retain their three-file
contract; their local baseline is staged with the first implementation change.

The baseline-scoped setup check inspects each subsequent commit's message and
added lines and paths, including intermediate commits that later removed a term.
Deleted content is not new content. Merge additions are compared with the first
parent while new commits on other parents are also visited. Earlier commits are
outside this check. Staged additions are checked by the pre-commit hook; new
messages by commit-msg; the full post-baseline range by pre-push. Manifest-bound
font additions are checked through their textual name-table projection. Unknown
binary additions remain refused.

Before publication, `scripts/guardrails.py setup HEAD --tree` also checks every
current tracked path and its content. Run this on every branch to be published.
A passing scoped check does not imply that unchanged legacy text is clear; the
current-tree check supplies that separate result. Neither result grants approval.
Destination branch refs are checked with the local setup policy and should be
selected explicitly, independent of local branch names.

Independent review policy is external as specified in ADR 003. Public statuses
use `review/independent`, include the verdict and short SHA, and omit reviewer
identity details. All local policies and hook paths remain outside published
content, while current source, tests and documentation stay reproducible.
