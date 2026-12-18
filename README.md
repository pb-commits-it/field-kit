# Field kit

Shared evidence formats, synthetic data and repository controls for fictional client engagements. Every example is a demo using synthetic data.

This repository is being built locally. The first implemented unit installs fleet-chained hooks and personal commit identity, checks every pushed commit for identity and secrets, and fails closed on a confidential external name policy. Deployment and publication remain separate decisions.

Run the current Python checks with `uv sync --locked`, then `uv run --locked pytest`, `uv run --locked ruff check .` and `uv run --locked mypy`. Install the hooks in a consuming repository with `scripts/install-guardrails.sh /path/to/repository`. The installer refuses conflicting files and never changes global Git settings.

The complete adoption guide, evidence-format documentation and deployment drafts follow in subsequent local units.
