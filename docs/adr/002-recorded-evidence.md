# Recorded evidence and trace projection

The kit implements the common field.recorded-run.v1 envelope and the llm.chat.v1 profile. The CI and ingestion profiles are reserved for their respective project implementations; the current validator rejects them. Examples use the separate field.example-run.v1 schema, with recorded false and no recording date, and contain no measured model results. ADR 007 records the owner-directed narrowing.

The writer produces content-addressed payloads and a separate release binding. Verification checks strict schemas, the transitive reference graph, payload bytes and lengths, root and inventory binding, private-field exclusions, a complete case census and recomputed aggregates. Consumers can read only verified, listed payloads. Hash integrity does not authenticate the publisher; the signed release clearance supplies that separate trust boundary.

The scoring method field.ticket-score.v1 counts all declared cases, including failed, missing, blocked and not-run outcomes. Correctness compares completed final states with the declared oracle and required approval. Action counts are preserved from the public per-case scoring evidence. The verifier recomputes the published totals; it does not recreate a historical model execution or independently adjudicate its scoring annotations.

The generic trace projection has its own field.trace.v1 schema and 1.0.0 projection version. Its ordered events must match the envelope and reference verified public evidence.

Downstream trace compatibility is not yet validated. No downstream schema is available to validate against. The trace projection is versioned so that an adapter can be added when a contract is published.

Build and validate an adapter against the actual published contract when it becomes available. No adapter or compatibility claim is part of this implementation.

## Naming change (2026-12-18)

The model payload profile is named `llm.chat.v1`, and its source request schema `chat.request.v1`, by the owner's decision of 2026-12-18 that the kit carries no reference to a separate private project. This is a rename only: the `field.recorded-run.v1` and `field.example-run.v1` envelopes, every field and every check are unchanged. The example fixtures were regenerated from the renamed inputs.
