# 008 — Manifest-bound font projections

Status: owner direction recorded 2026-12-18. `@field-kit/design` (`packages/design/fonts/`) vendors five subset SIL OFL-1.1 WOFF2 fonts bound by `.field/binaries.json`; all other binary kinds remain fail-closed.

Binary files fail closed unless the same tracked tree contains
`.field/binaries.json` with schema `field.binaries.v1`. Every entry declares path,
SHA-256, byte count, kind, SPDX license id, tracked license path, HTTPS source URL
and upstream version. Only kind `font` with WOFF2, WOFF, TTF or OTF is supported;
allowed license ids are OFL-1.1, Apache-2.0 and MIT. Manifest metadata does not grant
a license; the adopter reviews the actual upstream license before vendoring.

The checker binds the bytes and reads every font name-table record with fontTools
4.61.1; brotli 1.2.1 enables WOFF2. A strict text projection is checked by the local
content-mode name policy and rejects trial, demo, evaluation and non-commercial
wording. Projection failures never clear a file or print the name-table contents.
A missing declaration, license file, valid digest or supported kind exits nonzero
with the affected path. Other binary kinds, including raster images, PDFs and
archives, require another reviewed projection; none is added here.

History validates every tree's manifest and license references even when font
bytes appeared earlier. Non-private local history verification (`scripts/guardrails.py history`) repeats integrity, license-metadata and font
wording checks without the private denylist. Local clearance scans the projection
before signing the complete release inventory, including the binary bytes,
manifest and license file. Tag receipt verification binds those exact bytes;
the private policy remains outside non-private verification. No images or generic binary bypass exists.

The application dependency lock and `toolchain/font-requirements.txt` pin the two
packages. The latter includes upstream release hashes for the separate hook-tool
environment. `scripts/setup-guardrail-tools.sh` uses frozen hash-checked installs;
hooks use that environment when present. Local profile scaffolding provisions it via
`scripts/setup-guardrail-tools.sh` for history verification. A web-only application still needs no Python application lockfile.
Tests generate synthetic fonts in temporary output directories.

References: [fontTools TTFont](https://fonttools.readthedocs.io/en/latest/ttLib/ttFont.html),
[pinned fontTools release](https://pypi.org/project/fonttools/4.61.1/), and
[pinned brotli release](https://pypi.org/project/brotli/1.2.1/).
