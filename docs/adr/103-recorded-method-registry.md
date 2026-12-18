# 103 — Pluggable recorded scoring methods, optional trace projections, and string public seeds

Status: owner direction recorded 2026-12-18.

Platform ADR 010 §3 establishes that standalone projects define their own
project-specific scoring schemas and trace views rather than forcing every
project's domain logic into `field-kit`, and that a bundle's trace consists of
its ordered events and source references.

Both `field.recorded-run.v1` and `field.example-run.v1` remain unreleased in
`0.1.0`. Because all three changes below relax earlier kit-only restrictions
without invalidating existing envelopes, existing producers stay valid without a
schema version bump:

1. **Method plugin registry (`fieldkit.recorded_methods`).** `evaluation.method`,
   `evaluation.aggregates.method` and `provenance.scorer` accept any strict
   versioned method identifier (`<namespace>.<name>.v<major>`) and must agree.
   In Python, `recorded verify` resolves the method through
   `importlib.metadata.entry_points(group="fieldkit.recorded_methods")` and
   fails closed when no plugin (or more than one plugin) is installed, or when
   the plugin's recomputation fails or disagrees with `evaluation.aggregates`.
   `field.ticket-score.v1` remains registered as the kit's built-in method;
   standalone repositories register their own method identifiers in their own
   packages. In TypeScript, `verify` accepts an optional `methods` map alongside
   the built-in `field.ticket-score.v1` verifier and fails closed with an
   explicit `Unverified method: <method>` error whenever a bundle declares a
   method with no registered verifier.
2. **Optional `payload.trace.projection` (omitted when absent, never `null`).**
   Per ADR 010 §3, `payload.trace` requires `schema` and `events` (`0..N-1`
   contiguous sequence numbers and verified `source` file references). When
   `projection` is omitted, no separate `field.trace.v1` projection file is
   required. When `projection` is present, it must be a valid `field.trace.v1`
   projection object (not `null`) whose `events` match `payload.trace.events`.
3. **String or integer `provenance.public_seed`.** `provenance.public_seed`
   accepts either a non-negative safe integer or a non-empty, non-whitespace
   string seed identifier, rejecting booleans, floats, `null`, empty strings and
   structured values.
