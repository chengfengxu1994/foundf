"""Read-only projection of the synthetic demo result."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from foundf_demo.core import SCHEMA_VERSION

PUBLIC_FIELDS = (
    "schema_version",
    "generated_at",
    "dataset",
    "factors",
    "walk_forward",
    "research_only",
    "production_change_allowed",
    "automatic_trade_allowed",
    "limitations",
)


class DemoResultError(ValueError):
    def __init__(self, code: str) -> None:
        self.code = code
        super().__init__(code)


def load_demo_result(data_root: str | Path) -> dict[str, Any]:
    root = Path(data_root)
    path = root / "demo" / "latest.json"
    if not path.is_file():
        raise DemoResultError("DEMO_NOT_INITIALIZED")
    try:
        if path.stat().st_size > 2_000_000:
            raise DemoResultError("DEMO_RESULT_INVALID")
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise DemoResultError("DEMO_RESULT_INVALID") from exc
    if not isinstance(payload, dict):
        raise DemoResultError("DEMO_RESULT_INVALID")
    dataset = payload.get("dataset")
    factors = payload.get("factors")
    walk_forward = payload.get("walk_forward")
    if (
        payload.get("schema_version") != SCHEMA_VERSION
        or not isinstance(dataset, dict)
        or dataset.get("synthetic") is not True
        or not isinstance(factors, dict)
        or not isinstance(factors.get("selected"), list)
        or not isinstance(walk_forward, dict)
        or not isinstance(walk_forward.get("windows"), list)
        or not walk_forward["windows"]
        or not isinstance(payload.get("limitations"), list)
        or payload.get("research_only") is not True
        or payload.get("automatic_trade_allowed") is not False
        or payload.get("production_change_allowed") is not False
    ):
        raise DemoResultError("DEMO_RESULT_INVALID")
    return {key: payload[key] for key in PUBLIC_FIELDS if key in payload}
