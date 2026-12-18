"""Example-only bundle inputs. These are not measured model results."""

from __future__ import annotations

from typing import Any

from fieldkit.common import canonical, digest
from fieldkit.recorded import recompute


def example_inputs() -> tuple[dict[str, Any], dict[str, dict[str, Any]]]:
    def ref(name: str) -> dict[str, str]:
        return {"file": name}

    def unavailable(unit: str) -> dict[str, Any]:
        return {
            "value": None,
            "unit": unit,
            "provenance": "example fixture",
            "reason": "No measurement was made for this example",
        }

    raw = {
        "schema": "field.ticket-score.v1",
        "cases": [
            {
                "id": "example-complete",
                "split": "development",
                "scenario_family": "boundary",
                "cluster": "example",
                "position": 0,
                "expected_state": "applied",
                "approval_required": True,
            },
            {
                "id": "example-missing",
                "split": "held-out",
                "scenario_family": "conflict",
                "cluster": "example",
                "position": 1,
                "expected_state": "applied",
                "approval_required": True,
            },
        ],
        "outcomes": [
            {
                "case_id": "example-complete",
                "status": "completed",
                "final_state": "applied",
                "resolved": True,
                "escalated": False,
                "approval_observed": True,
                "proposed_wrong_actions": 0,
                "attempted_wrong_actions": 0,
                "committed_wrong_actions": 0,
                "lineage": "example-attempt-1",
                "evidence": [ref("delivered")],
            },
            {
                "case_id": "example-missing",
                "status": "missing",
                "final_state": None,
                "resolved": False,
                "escalated": False,
                "approval_observed": False,
                "proposed_wrong_actions": 0,
                "attempted_wrong_actions": 0,
                "committed_wrong_actions": 0,
                "lineage": "example-attempt-2",
                "evidence": [ref("failure")],
            },
        ],
    }
    payloads = {
        "ticket": {
            "body": canonical(
                {"synthetic": True, "id": "example-ticket", "text": "Example credit request"}
            ),
            "mime": "application/json",
            "role": "fixture",
        },
        "received": {
            "body": canonical({"messages": [{"role": "user", "content": "Example request"}]}),
            "mime": "application/json",
            "role": "request",
        },
        "forwarded": {
            "body": canonical(
                {"messages": [{"role": "user", "content": "Example forwarded request"}]}
            ),
            "mime": "application/json",
            "role": "request",
        },
        "upstream": {
            "body": canonical({"text": "Example response"}),
            "mime": "application/json",
            "role": "response",
        },
        "delivered": {
            "body": canonical({"text": "Example delivered response", "state": "applied"}),
            "mime": "application/json",
            "role": "delivered",
        },
        "failure": {
            "body": canonical({"state": "missing", "reason": "Example unavailable attempt"}),
            "mime": "application/json",
            "role": "evidence",
        },
        "score": {"body": canonical(raw), "mime": "application/json", "role": "scoring"},
    }
    manifest = {
        "schema": "field.example-run.v1",
        "identity": {
            "run_id": "example-run",
            "engagement": "support-distributor-demo",
            "project": "durable-approval-gate",
            "scenario": "example-boundary",
            "recorded_at": None,
            "recorded_at_unavailable_reason": "No run was captured; this is an illustrative example",
            "profile": "llm.chat.v1",
        },
        "labels": {
            "recorded": False,
            "example": True,
            "synthetic": True,
            "fictional_client": True,
            "kind": "model",
        },
        "provenance": {
            "source_commit": "0" * 40,
            "build_commit": "0" * 40,
            "generator": "example-fixture.v1",
            "public_seed": 7,
            "fixture_manifest_sha256": digest(canonical({"example": True})),
            "recorder": "example-fixture.v1",
            "exporter": "field.projection.v1",
            "scorer": "field.ticket-score.v1",
            "source_schemas": [{"schema": "chat.request.v1", "version": "1.0.0"}],
            "ci_url": None,
            "ci_attempt": None,
            "ci_unavailable_reason": "Example fixture, not a CI recording",
            "evidence_kind": "example",
            "runtime": {"python": None, "sqlite": None, "platform": "example"},
        },
        "evaluation": {
            "method": "field.ticket-score.v1",
            "cases": [{"id": c["id"], "split": c["split"]} for c in raw["cases"]],
            "raw": ref("score"),
            "aggregates": recompute(raw),
        },
        "payload": {
            "profile": "llm.chat.v1",
            "source_run_id": "example-source",
            "source_attempt_ids": ["example-attempt-1", "example-attempt-2"],
            "input": {
                "ticket": ref("ticket"),
                "requests": [
                    {"order": 0, "received": ref("received"), "forwarded": ref("forwarded")}
                ],
            },
            "output": {
                "state": "partial",
                "error": "Example missing second attempt",
                "responses": [
                    {
                        "order": 0,
                        "upstream": ref("upstream"),
                        "delivered": ref("delivered"),
                        "finish_reason": "example",
                        "display_text": "Example delivered response",
                        "tool_calls": [],
                    }
                ],
            },
            "model_card": {
                "family": "example",
                "variant": "example",
                "origin": "example",
                "repository": None,
                "revision": None,
                "publisher_card": None,
                "weights": [],
                "source_status": "example",
                "unavailable_reason": "No model was invoked",
            },
            "engine": {
                "name": "example",
                "version": "example",
                "build": "example",
                "base_commit": None,
                "patch_digest": None,
                "modified": False,
            },
            "configuration": {
                "quantization": {
                    "format": None,
                    "scheme": None,
                    "bits_per_weight": None,
                    "reason": "Example only",
                },
                "placement": "example",
                "context_limit": None,
                "output_limit": None,
                "sampling": {"temperature": None, "top_p": None, "seed": None},
                "cache": None,
                "reasoning": None,
            },
            "timing": {
                "requests": [
                    {
                        "received_ns": "1797465600000000001",
                        "delivered_ns": None,
                        **{
                            k: unavailable("ms")
                            for k in [
                                "queue_ms",
                                "ttft_ms",
                                "decode_ms",
                                "engine_ms",
                                "delivery_ms",
                                "total_ms",
                                "held_ms",
                            ]
                        },
                    }
                ],
                "attempt": {
                    k: unavailable("s")
                    for k in [
                        "active_seconds",
                        "wall_seconds",
                        "model_seconds",
                        "tool_wait_seconds",
                        "overhead_seconds",
                    ]
                },
            },
            "tokens": {
                "engine": unavailable("tokens"),
                "reference": unavailable("tokens"),
                "tokenizer": None,
                "method": "example-unavailable",
            },
            "energy": [
                {
                    "kind": "measured-gpu",
                    "joules": unavailable("J"),
                    "baseline_joules": unavailable("J"),
                    "adjusted_joules": unavailable("J"),
                    "uncertainty_joules": unavailable("J"),
                    "valid": False,
                    "flags": ["unavailable"],
                    "window": None,
                    "sensor": None,
                    "method": "example-unavailable",
                    "parameters": None,
                }
            ],
            "ticket_score": ref("score"),
            "trace": {
                "events": [
                    {
                        "sequence": 0,
                        "kind": "request",
                        "source": ref("received"),
                        "state": "example",
                    },
                    {"sequence": 1, "kind": "error", "source": ref("failure"), "state": "missing"},
                ],
                "projection": None,
            },
        },
    }
    trace = manifest["payload"]["trace"]
    trace["schema"] = "field.trace.v1"
    trace["projection"] = {"schema": "field.trace.v1", "version": "1.0.0", "data": ref("trace")}
    payloads["trace"] = {
        "body": canonical({"schema": "field.trace.v1", "events": trace["events"]}),
        "mime": "application/json",
        "role": "trace",
    }
    return manifest, payloads
