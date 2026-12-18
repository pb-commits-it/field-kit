# 006 — Initial main and preserved merge history

Status: owner decision recorded 2026-12-18; implementation remains local.

Ordinary commits require the personal noreply author and committer. Only a commit
with at least two parents may use exactly `GitHub <noreply@github.com>` as committer;
its author must still be `pb-commits-it <288492227+pb-commits-it@users.noreply.github.com>`.
Before any web merge, enable GitHub's **Keep my email address private** account
setting and verify that the author uses this address. A mismatched merge author
fails with a fixed privacy-precondition diagnostic. No other identity is accepted.
Main's pull-request rule permits only `merge`: squash is forbidden and rebasing
would rewrite the original commit timestamps. Readback verifies this exact list.

`scripts/bootstrap-repo.sh prepare NEW_DIRECTORY --license-file APPROVED_FILE`
creates a new local main root commit containing only a README stub, `.gitignore`
and the exact license Paul selected. There is no selected license in this kit;
the script has a TODO and refuses preparation until one is provided. Hooks and
personal identity are installed before committing. Hook sources remain untracked
for the first implementation PR, so the root commit has only the three files.
Existing repositories and files are never replaced by this procedure.

After Paul's explicit first-publication approval and separate creation of an empty
repository, run `scripts/bootstrap-repo.sh publish DIRECTORY pb-commits-it/REPO
--first-publication-approved`. This flag records an approval already obtained; it
is not itself approval. The procedure verifies the personal account, root commit,
exact tracked files and empty remote; pushes only main once; immediately applies
both rulesets and verifies readback; then confirms the remote main SHA. If any
step fails, stop and have the owner resolve it before pushing any other branch.
All later changes use pull requests. Do not rerun bootstrap against populated main.
No repository creation, public push or ruleset application was performed for F1;
only mocks exercise publication ordering and failures.

The [GitHub Rulesets API](https://docs.github.com/en/rest/repos/rules#create-a-repository-ruleset)
is the readback contract. Additional server-default dictionary fields are accepted;
requested values, rule types, list membership, active enforcement and an empty
bypass list must all match.
