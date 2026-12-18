# Runtime support and project pins

The library supports Python >=3.12,<3.14. Project 7, its first consumer, fixes Python 3.12 in its approved architecture. The kit therefore develops and tests primarily with the 3.12.12 standalone build dated 20260114, and runs compatibility tests with 3.13.11 from the same standalone build release. Code uses no feature newer than Python 3.12.

Each consuming project pins its exact interpreter build and loaded SQLite contract. A library compatibility range does not replace the project's runtime pin. The download inventory binds archive digests for macOS ARM64 and Linux x86-64; the runtime checker verifies the loaded SQLite source identity, compile features, FTS5, WAL, commit persistence and rollback, and records the full observed compile-option list.

Node 24.8.0 with npm 11.6.0 is a build tool. The kit starts no Node service. Frozen dependency installs use uv sync --locked and npm ci --ignore-scripts. The locked standalone runtime and scanner install into the checkout's ignored .toolchain directory; setup does not alter global toolchains.

Local macOS checks do not establish Linux ext4, pidfd, systemd/cgroup or deployment parity. The CI templates include both Python interpreters. Project 7 supplies the real Linux crash and host-isolation evidence before deployment.
