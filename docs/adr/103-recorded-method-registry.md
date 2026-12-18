# 103 — Pluggable recorded scoring methods, optional trace projections, and string public seeds

Status: owner direction recorded 2026-12-18.

Platform ADR 010 §1 establishes that standalone projects define their own
project-specific scoring methods without hard-coding project identifiers in
`field-kit`, while ADR 010 §3 defines the `llm.chat.v1` profile and specifies
that a bundle's trace consists of its ordered events and source references.

Both `field.recorded-run.v1` and `field.example-run.v1` remain unreleased in
`0.1.0`. Because all three changes below relax earlier kit-only restrictions
without invalidating existing envelopes, existing producers stay valid without a
schema version bump:

1. **Method plugin registry (`fieldkit.recorded_methods`).** `evaluation.method`,
   `evaluation.aggregates.method` and `provenance.scorer` accept any strict
   versioned method identifier (`<namespace>.<name>.v<major>`) and must agree.
   - **Python contract:** `recorded verify` resolves the method through
     `importlib.metadata.entry_points(group="fieldkit.recorded_methods")`. Each
     plugin is a callable `(manifest: dict[str, Any], contents: dict[str, bytes]) -> dict[str, Any]`
     receiving defensive copies of the manifest and verified payload bytes and
     returning the recomputed `evaluation.aggregates` object. Verification fails
     closed (`InvalidArtifact`) when zero or multiple entry points match, when
     entry-point import or execution fails, or when canonical JSON serialization
     of the returned dict differs from `evaluation.aggregates`. `field.ticket-score.v1`
     is registered in `[project.entry-points."fieldkit.recorded_methods"]` as the
     kit's built-in method; standalone repositories register their own method IDs
     in their own `pyproject.toml`.
   - **TypeScript contract:** `verify(manifestPath, options)` accepts
     `VerifyOptions.methods?: Record<string, RecordedMethodPlugin>` alongside the
     built-in `field.ticket-score.v1` verifier, rejects attempts to override
     built-in method IDs, passes cloned `manifest` and `Buffer` copies to the
     plugin, and fails closed with `Unverified method: <method>` when no verifier
     is registered for the bundle's method.
2. **Optional `payload.trace.projection` (omitted when absent, never `null`).**
   Per ADR 010 §3, `payload.trace` requires `schema` and `events` (`0..N-1`
   contiguous sequence numbers and verified `source` file references). When
   `projection` is omitted, no separate `field.trace.v1` projection file is
   required. When `projection` is present, it must be a valid `field.trace.v1`
   projection object (not `null`) whose `events` match `payload.trace.events`.
3. **String or integer `provenance.public_seed`.** `provenance.public_seed`
   accepts either a non-negative safe integer or an ASCII identifier matching
   `^[A-Za-z0-9][A-Za-z0-9._-]*$(?!\n)`, rejecting booleans, floats, `null`, empty or
   whitespace strings, trailing newlines, control/invisible characters, and structured
   values identically across Python and ECMAScript.
