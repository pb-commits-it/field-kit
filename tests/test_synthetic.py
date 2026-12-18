from pathlib import Path

import pytest
from fieldkit.common import canonical
from fieldkit.demo_label import labels
from fieldkit.synthetic import SCENARIOS, generate


def test_deterministic_public_seed_and_separate_split_families() -> None:
    first = generate(7)
    assert canonical(first) == canonical(generate(7))
    assert canonical(first) != canonical(generate(8))
    held = generate(8, "held-out")
    assert not set(first["manifest"]["families"]) & set(held["manifest"]["families"])
    left_ids = {r["id"] for rows in first["records"].values() for r in rows}
    right_ids = {r["id"] for rows in held["records"].values() for r in rows}
    assert left_ids.isdisjoint(right_ids)
    assert len(first["records"]["tickets"]) == len(SCENARIOS)
    assert all(r["synthetic"] for rows in first["records"].values() for r in rows)
    assert all("allowed_action" not in row for row in first["records"]["tickets"])


def test_boundary_oracles_and_exact_unicode_byte_spans() -> None:
    bank = generate(7)
    by_id = {o["ticket_id"]: o for o in bank["oracles"]}
    for ticket in bank["records"]["tickets"]:
        if ticket["family"].endswith("/below-threshold"):
            assert not by_id[ticket["id"]]["approval_required"]
        if ticket["family"].endswith("/at-threshold"):
            assert by_id[ticket["id"]]["approval_required"]
    for claim in bank["records"]["claims"]:
        raw = claim["text"].encode()
        assert len(claim["canary_spans"]) == 2
        for span in claim["canary_spans"]:
            assert raw[span["start_byte"] : span["end_byte"]].decode() == span["value"]


def test_fixture_matches_generator() -> None:
    fixture = Path(__file__).parent / "fixtures/synthetic-example.json"
    assert fixture.read_bytes() == canonical(generate(7))


def test_labels_do_not_claim_uncaptured_results() -> None:
    assert labels("model")[-1] == "Planned model run"
    assert labels("model", example=True)[-1] == "Example model run"
    assert labels("model", evidence=True)[-1] == "Recorded model run"
    assert "Synthetic data" not in labels("visitor")
    with pytest.raises(ValueError):
        generate(-1)
