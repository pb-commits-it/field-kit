# Runtime support and project pins

The library supports Python >=3.12,<3.14. Its initial consuming service fixes Python 3.12 in its approved architecture. The kit therefore develops and tests primarily with the 3.12.12 standalone build dated 20260114, and runs compatibility tests with 3.13.11 from the same standalone build release. Code uses no feature newer than Python 3.12.

Each consuming project pins its exact interpreter build and loaded SQLite contract. A library compatibility range does not replace the project's runtime pin. The download inventory binds archive digests for macOS ARM64 and Linux x86-64; the runtime checker verifies the loaded SQLite source identity, compile features, FTS5, WAL, commit persistence and rollback, and records the full observed compile-option list.

Node 24.8.0 with npm 11.6.0 is a build tool, and `uv` is accepted across the tested range `>=0.9.26,<0.11.0`. The kit starts no Node service. Frozen dependency installs use `uv sync --locked` and `npm ci --include=dev --ignore-scripts` so `devDependencies` are installed even when `NODE_ENV=production` is set in the caller's environment. The locked standalone runtime and scanner install into the checkout's ignored `.toolchain` directory; setup does not alter global toolchains or Git configuration.

Local macOS checks do not establish Linux ext4, pidfd, systemd/cgroup or deployment parity. Local opt-in verification covers both pinned interpreters (`3.12.12` default, `FIELD_PYTHON=3.13.11` compatibility run). Consuming services supply the real Linux crash and host-isolation evidence before deployment.
