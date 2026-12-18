# Repository guardrails

The shared kit installs local identity settings and three hooks. Each hook invokes the corresponding fleet hook first. Message bytes are preserved before that invocation, then checked afterward, so a fleet sanitizer cannot convert a prohibited original into an accepted message.

The push check walks every commit in each pushed range, including intermediate snapshots, and runs the secret scanner. Names are checked against an owner-controlled external policy, never shipped in the repository. Missing, unreadable and empty policies fail closed. The checker returns a decision without disclosing matches. Binary files require a reviewed textual projection; the font-only field.binaries.v1 contract in ADR 008 is the first supported kind. Undecodable or unlisted files are never treated as cleared.

The installer refuses to overwrite different existing files or an unrelated local hooks path. Existing legacy hooks remain in place and can be reached through the fleet wrappers. CI checks are separate from local hooks because local configuration can be bypassed. Publication still requires its own approval and authenticated clearance receipt.

Explicit --upgrade-from mode verifies every installed file against a local kit commit before replacing any file. It prints only public source-file digests and the from/to commits, and refuses local edits or unknown files. Legacy hook integration remains explicit.
