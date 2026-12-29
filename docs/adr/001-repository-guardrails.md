# Repository guardrails

The shared kit separates file installation (`scripts/install-guardrails.sh`) from maintainer Git configuration (`scripts/maintainer-setup.sh`). Normal setup (`scripts/setup.sh`) and file installation never alter a clone's Git identity, commit signing, or `core.hooksPath`. When a maintainer explicitly runs `scripts/maintainer-setup.sh`, it configures repo-local identity, SSH commit signing, and the three `.githooks/` hooks, invoking any configured preceding hook first. Message bytes are preserved before that invocation, then checked afterward, so a preceding hook cannot convert a prohibited original into an accepted message.

The push check walks every commit in each pushed range, including intermediate snapshots, and runs the secret scanner. Names are checked against an owner-controlled external policy, never shipped in the repository. Missing, unreadable and empty policies fail closed. The checker returns a decision without disclosing matches. Binary files require a reviewed textual projection; the font-only field.binaries.v1 contract in ADR 008 is the first supported kind. Undecodable or unlisted files are never treated as cleared.

The installer refuses to overwrite different existing files or an unrelated local hooks path. Existing legacy hooks remain in place and can be reached through explicitly configured hook chaining. Standalone local/offline history verification (`scripts/guardrails.py history`) remains separate from Git hooks because local hook configuration can be bypassed, while `scripts/verify.sh` runs local lint, type, test, build, and zero-workflow verification. Publication still requires its own approval and authenticated clearance receipt.

Explicit --upgrade-from mode verifies every installed file against a local kit commit before replacing any file. It prints only public source-file digests and the from/to commits, and refuses local edits or unknown files. Legacy hook integration remains explicit.

An inherited hook directory is captured only in local Git configuration under
`fieldkit.chainedHooksPath`. An unrelated existing local hook path still requires
explicit integration. Source files contain no owner-specific hook directory.
Local attribution terms are read from an external policy; non-private history
verification (`scripts/guardrails.py history` without `--private`) uses only generic
attribution patterns. Setup-content checks and their recorded baseline are
specified by ADR 009. The installer creates a missing baseline from the consumer's
current tip, never from the kit's history, and preserves an existing baseline.
