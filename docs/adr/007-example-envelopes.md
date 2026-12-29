# 007 — Examples cannot claim recordings

Status: owner direction recorded 2026-12-18.

The recorded-evidence contract (ADR 002) describes real recordings and remains unchanged.
`field.recorded-run.v1` retains that envelope and admits only captured evidence.
This narrows the kit's earlier acceptance; it does not change the `field.recorded-run.v1` captured-run schema.

Unexecuted illustrations use `field.example-run.v1`: the same graph, release
binding, privacy checks, failure census and aggregate recomputation, with
`labels.recorded: false`, `labels.example: true`, `identity.recorded_at: null`, a
non-empty `recorded_at_unavailable_reason`, and `evidence_kind: example`.
The verifier rejects cross-schema labels and any fabricated recording date on an
example. The CLI prints PASS plus the actual schema identifier. The TypeScript
reader exposes `isRecorded` from its validated schema; pages derive their labels
from that value. Schema and integrity validation do not prove an inference occurred.

Both existing example fixtures have been converted in place. Their historical
folder names are preserved to avoid deleting files or breaking existing paths;
neither fixture claims a captured run. One is intentionally missing its required
trace projection and remains a rejection fixture. In-memory recording-contract
unit inputs test the schema and are not published evidence of a model execution.
