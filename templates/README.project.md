# `<repo-slug>`

> **Demo · fictional client · synthetic data.** <Fictional Company Name> is a <one-sentence fictional trade>. Every record, identifier, and policy fixture in this repository is synthetic and deterministically generated from public seed `<seed-id>`.

Write two or three plain sentences explaining what problem this tool solves, how it works end to end, and what the visitor can inspect or run locally. Follow immediately with a short concrete example showing one input and its verified output.

![Overview screen in light mode](docs/screenshots/overview-light.png)

## Quickstart

**Prerequisites:** `uv` (`>=0.9.26,<0.11.0`), Node.js `24.8.0`, and `npm` `11.6.0` (macOS `arm64` or Linux `x86_64`).

```sh
scripts/setup.sh fullstack
scripts/verify.sh
```

`scripts/setup.sh` installs the pinned Python runtime under `.toolchain/` and project dependencies without modifying your Git identity, signing settings, or hooks.

## Results

| Evaluation set | Sample size (`n`) | Primary metric (95% CI) | Secondary metric | Reproducing command |
|---|---:|---:|---:|---|
| Held-out synthetic split | `300` | `0.0%` (`0.0%–1.3%`) | `0.0%` | `uv run --locked <cli> verify` |

Full artifact digests and reproducibility receipts live in `docs/reproducibility.md`.

## Limits

- **Synthetic single-author corpus:** Inputs and reference labels come from deterministic templates seeded with `<seed-id>`, so in-distribution scores are regression checks rather than production recall estimates.
- **Out-of-distribution & paraphrase coverage:** State measured paraphrase or out-of-distribution performance alongside in-distribution results.
- **Unmeasured or planned stages:** Clearly state any model or cluster pass that has not yet been executed on target hardware.
- **Single-host timings:** Latency and memory figures depend on the host CPU/GPU and OS kernel.

## Documentation and licence

- Architecture and data flow: [`docs/architecture.md`](docs/architecture.md)
- Decision records: [`docs/adr/`](docs/adr/)
- Licence: see [`LICENSE`](LICENSE)
