# 006 — Initial main and preserved merge history

Status: owner decision recorded 2026-12-18; publication implementation tested locally.

Ordinary commits require the personal noreply author and committer. Only a commit
with at least two parents may use exactly `GitHub <noreply@github.com>` as committer;
its author email must still be `288492227+pb-commits-it@users.noreply.github.com`.
Only this web-flow merge case permits a different author name, because GitHub uses
the account's profile name. The name passes the same attribution checks and, in
private history checks, the confidential name policy. Ordinary commits and merges
with a personal committer retain the exact `pb-commits-it` author name.
Before any web merge, enable GitHub's **Keep my email address private** account
setting when available, and always request this exact address explicitly with
`gh pr merge --merge --author-email 288492227+pb-commits-it@users.noreply.github.com
--match-head-commit <reviewed-sha>`. A refused or unreadable privacy state remains
unconfirmed; never omit the author argument after a rejection. Read back every
reachable branch/tag commit after the merge and before publication. A mismatched merge author
fails with a fixed privacy-precondition diagnostic. No other identity is accepted.
Main's pull-request rule permits only `merge`: squash is forbidden and rebasing
would rewrite the original commit timestamps. Readback verifies this exact list.

`scripts/bootstrap-repo.sh prepare NEW_DIRECTORY --repo-name REPO --license-file
APPROVED_FILE` creates a new local main root commit containing only a repo-named
README stub, `.gitignore` and the byte-identical license selected by the owner.
Hooks and personal identity are installed before committing. Hook sources remain
untracked for the first implementation PR, so the root has only the three files.
Existing repositories and files are never replaced by preparation. The selected
license is an explicit input; the kit never infers one for another project.

After explicit first-publication approval and separate creation of an empty public
repository, run `scripts/bootstrap-repo.sh publish DIRECTORY pb-commits-it/REPO
--first-publication-approved --evidence-directory NEW_EVIDENCE_DIRECTORY`. The flag
records approval already obtained; it is not itself approval. The procedure checks
the personal account, exact root files, identity and empty remote; pushes main once;
immediately applies both rulesets and verifies readback; applies the repository
settings below with readback; then confirms the remote main SHA. Observed rulesets,
settings and SHA are saved in the initially empty evidence directory. A failure
stops without retries. The owner resolves failures before any other branch push.
Do not rerun publication against a populated remote.

When the owner orders a repository kept private until after its first merge, run
`scripts/bootstrap-repo.sh create-private DIRECTORY pb-commits-it/REPO
--private-creation-approved --evidence-directory NEW_EVIDENCE_DIRECTORY` instead,
optionally with `--description TEXT`. It makes the same root, identity, empty-remote
and evidence checks as `publish`, creates the repository private through the API
(GitHub refuses an existing name), binds later steps to the returned repository
identifier, pushes main once, and applies and reads back the same rulesets and
settings. It never changes visibility. GitHub can withhold some controls from a
private repository: rulesets may be refused, or configured without being reported
for main, and secret scanning, push protection and fork approval may be refused or
left off. Private mode records each of these in `controls.json`, with the HTTP status
where GitHub refused, rather than skipping it silently. Every other control, and any
ruleset that is configured, must read back exactly. While GitHub may not enforce the
rulesets, the merge preflight must itself require every required context and the
exact-head `review/independent` status.

`scripts/bootstrap-repo.sh make-public pb-commits-it/REPO --publication-approved
--repository-id ID --evidence-directory NEW_EVIDENCE_DIRECTORY` is the separate,
explicit publication step. It refuses unless the named repository is private with
that identifier, switches it public, then re-applies and reads back both rulesets and
every setting with nothing tolerated, and requires GitHub to report every main ruleset
rule for main. Run the all-branch and tag identity readback immediately before it and
again after it. A failure after the switch leaves the repository public and stops
without retries; the owner decides the next step.

The repository settings allow merge commits, disable squash and rebase, turn off
wiki and projects, and enable secret scanning and push protection. Public mode
requires a public repository and tolerates no missing control. Actions use
read-only default token permissions, cannot approve pull requests, and require
approval for every external contributor's fork pull-request workflows. Every
setting has a documented REST field; no requested control is silently omitted:

- [Update a repository](https://docs.github.com/en/rest/repos/repos#update-a-repository):
  `allow_merge_commit`, `allow_squash_merge`, `allow_rebase_merge`, `has_wiki`,
  `has_projects`, `security_and_analysis.secret_scanning.status` and
  `security_and_analysis.secret_scanning_push_protection.status`.
- [Default workflow permissions](https://docs.github.com/en/rest/actions/permissions#set-default-workflow-permissions-for-a-repository):
  `default_workflow_permissions: read`, `can_approve_pull_request_reviews: false`.
- [Fork contributor approval](https://docs.github.com/en/rest/actions/permissions#set-fork-pr-contributor-approval-permissions-for-a-repository):
  `approval_policy: all_external_contributors`.

From the clean implementation repository root, run `scripts/bootstrap-repo.sh
connect pb-commits-it/REPO BRANCH`. It fetches published main and refuses anything
except the single bootstrap root with the three ordinary files, expected stub and
personal identity. It requires the named branch checked out and the personal
identity configured. It refuses a branch already containing main, any unowned or
non-file document at an overlapping path, and a differing branch LICENSE. The
merge uses `--allow-unrelated-histories` and the fixed message `Connect
implementation history to initial main`. The branch README wins if present;
`.gitignore` is a stable union with branch lines first; LICENSE matches main exactly.
The private history check runs on both inputs and the actual two-parent result.
There is no rebase, history rewrite or timestamp change to existing commits. An
unexpected failure leaves the merge state available for inspection, never resets
or deletes it. A new merge SHA requires a fresh independent review. Later changes
use pull requests, with explicit noreply authors and recorded identity readbacks.

The [GitHub Rulesets API](https://docs.github.com/en/rest/repos/rules#create-a-repository-ruleset)
is the ruleset readback contract. Additional server-default dictionary fields are
accepted; requested values, rule types, list membership, active enforcement and an
empty bypass list must all match. API mutations are tested against mocks; history
connection is tested against throwaway local repositories. Hosted enforcement and
publication are separate operations whose receipts must show actual readback.
