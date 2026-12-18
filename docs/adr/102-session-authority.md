# 102 · The session/v1 visitor-session authority

Status: accepted for the project 7 build. It implements platform ADR 006's session authority and note N-01, and changes none of their decisions.

## Decision

`fieldkit.session` is the only issuer of the `field_visitor` cookie on the field host. Project 7's coordinator hosts it.

- **Token:** 32 random bytes, base64url. The registry stores only its SHA-256.
- **Cookie:** `Path=/; Secure; HttpOnly; SameSite=Strict`, no `Domain`, `Max-Age` equal to the server-side lifetime. Validation never extends it.
- **Minting** checks, in order: the exact `Origin`; the network identity (IPv4-mapped IPv6 counts as IPv4; an unusable address is refused); a valid presented cookie, which is reused and spends no budget; then the per-address, per-prefix (IPv4 /24 and IPv6 /56 by default) and aggregate budgets for the current window. Any refusal (403, 400, 429) allocates nothing.
- **Registry:** its own SQLite file, `session/v1/registry.db`, with `STRICT` tables, WAL, `synchronous=FULL` and explicit `BEGIN IMMEDIATE` writes. It sits apart from every service's ledger (N-01).
- **No visitor text, no raw addresses:** budget counters are keyed by an HMAC of the address or prefix, under a random key stored in the registry.
- **Limits are parameters.** The service that hosts the authority chooses them, and they are to be measured (ADR 005).
- **Python 3.12 and 3.13:** the module uses only the standard library.

## Consequences

- Project 4's stateless search `POST` can skip minting under its own architecture. The authority has no opinion on routes.
- nginx's `auth_request` subrequest calls a handler in the hosting service that uses `validate`. That handler belongs to the service, not to the kit.
