"""Run the public demo with the production factor and walk-forward code paths."""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import duckdb
import numpy as np

from backtest_engine.v2 import (
    CostModel,
    PriceSeriesEvidence,
    TOTAL_RETURN_BASIS,
    UniverseMembership,
    WalkForwardEngine,
)
from backtest_engine.v2.runner import build_strategy
from foundf_db import Warehouse
from quant_strategy import FactorConfig
from quant_strategy import kernel

from .synthetic import ASSETS, BENCHMARK, DATASET_ID, START, load_synthetic_warehouse

SCHEMA_VERSION = "foundf.demo.v1"


def default_demo_root() -> Path:
    configured = os.getenv("FOUNDF_DEMO_ROOT")
    if configured:
        return Path(configured)
    return Path(os.getenv("FOUNDF_DATA_ROOT", "data")) / "demo"


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{path.name}.", suffix=".tmp", dir=path.parent
    )
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2, allow_nan=False)
            handle.write("\n")
        os.replace(temporary_name, path)
    except BaseException:
        try:
            os.unlink(temporary_name)
        except FileNotFoundError:
            pass
        raise


def _sha256(payload: Any) -> str:
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True, default=str).encode("utf-8")
    ).hexdigest()


def initialize_demo(root: str | Path | None = None) -> dict[str, Any]:
    demo_root = Path(root) if root is not None else default_demo_root()
    demo_root.mkdir(parents=True, exist_ok=True)
    warehouse = Warehouse(demo_root / "demo.duckdb")
    try:
        result = load_synthetic_warehouse(warehouse)
        result.update(
            {
                "status": "initialized",
                "root": str(demo_root),
                "database": "demo.duckdb",
                "synthetic": True,
            }
        )
        return result
    finally:
        warehouse.close()


def _closes(warehouse: Warehouse, symbol: str) -> np.ndarray:
    rows = warehouse.query(
        "SELECT close FROM daily_price WHERE symbol = ? ORDER BY date", [symbol]
    )
    return np.asarray([float(row["close"]) for row in rows], dtype=float)


def _latest_factor_result(warehouse: Warehouse) -> dict[str, Any]:
    config = FactorConfig()
    benchmark_closes = _closes(warehouse, BENCHMARK)
    benchmark_returns = np.diff(benchmark_closes) / benchmark_closes[:-1]
    scored: dict[str, tuple[dict[str, float], str]] = {}
    returns63: dict[str, np.ndarray] = {}
    closes_by_symbol: dict[str, np.ndarray] = {}
    for symbol in ASSETS:
        closes = _closes(warehouse, symbol)
        closes_by_symbol[symbol] = closes
        scored[symbol] = kernel.score_symbol(
            closes, None, benchmark_returns[-63:], config
        )
        recent = closes[-63:]
        returns63[symbol] = np.diff(recent) / recent[:-1]
    factors = {symbol: value[0] for symbol, value in scored.items()}
    scores = kernel.cross_sectional_scores(factors, config)
    allocation = kernel.weights_from_scores(
        scores,
        factors,
        returns63,
        config,
        value_source=kernel.build_value_source_counter(scored),
    )
    selected = allocation["diagnostics"]["selected"]
    latest_date = warehouse.query("SELECT MAX(date) AS day FROM daily_price")[0]["day"]
    return {
        "as_of": str(latest_date),
        "factor_model": "multifactor_v3",
        "value_source": "PRICE_PROXY_NO_FUNDAMENTAL_INPUT",
        "quality_growth_source": "PRICE_PROXY",
        "scores": {symbol: float(scores[symbol]) for symbol in sorted(scores)},
        "selected": [
            {
                "symbol": symbol,
                "target_weight": float(allocation["weights"][symbol]),
                "score": float(scores[symbol]),
                "factors": {
                    key: float(factors[symbol][key])
                    for key in ("value", "quality", "growth", "momentum", "risk")
                },
            }
            for symbol in selected
        ],
        "cash_weight": float(allocation["weights"]["CASH"]),
        "risk_budget": float(allocation["diagnostics"]["risk_budget"]),
    }


def _walk_forward(warehouse: Warehouse) -> dict[str, Any]:
    symbols = (*ASSETS, BENCHMARK)
    memberships = [
        UniverseMembership(
            symbol=symbol,
            effective_from=START.isoformat(),
            effective_to=None,
            source_id=DATASET_ID,
        )
        for symbol in ASSETS
    ]
    evidence = [
        PriceSeriesEvidence(
            symbol=symbol,
            basis=TOTAL_RETURN_BASIS,
            price_field="close",
            source_id=DATASET_ID,
        )
        for symbol in symbols
    ]
    benchmark_rows = warehouse.query(
        "SELECT date, close FROM daily_price WHERE symbol = ? ORDER BY date",
        [BENCHMARK],
    )
    benchmark_closes = tuple(
        (str(row["date"]), float(row["close"])) for row in benchmark_rows
    )
    engine = WalkForwardEngine(
        warehouse,
        train_months=12,
        test_months=3,
        step_months=3,
        minimum_universe_size=6,
        minimum_train_sessions=120,
        minimum_test_sessions=20,
    )
    return engine.run(
        build_strategy({}, benchmark_closes),
        strategy_id="synthetic-multifactor-demo",
        strategy_version="0.1.0",
        memberships=memberships,
        price_evidence=evidence,
        benchmark_symbol=BENCHMARK,
        benchmark_id=DATASET_ID,
        cost_model=CostModel(
            model_id="synthetic-nonzero-cost-v1",
            commission_bps=2.5,
            slippage_bps=15.0,
        ),
        start_date=START,
        end_date="2024-12-31",
    )


def run_demo(root: str | Path | None = None) -> dict[str, Any]:
    demo_root = Path(root) if root is not None else default_demo_root()
    initialize_demo(demo_root)
    warehouse = Warehouse(demo_root / "demo.duckdb")
    try:
        price_rows = warehouse.query(
            "SELECT date, symbol, open, high, low, close, volume, amount, "
            "adj_factor, source, quality_score FROM daily_price ORDER BY symbol, date"
        )
        factors = _latest_factor_result(warehouse)
        evidence = _walk_forward(warehouse)
    finally:
        warehouse.close()
    projected_windows = [
        {key: value for key, value in window.items() if key != "daily_net_returns"}
        for window in evidence["windows"]
    ]
    payload = {
        "schema_version": SCHEMA_VERSION,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "dataset": {
            "id": DATASET_ID,
            "synthetic": True,
            "redistributable": True,
            "rows": len(price_rows),
            "assets": list(ASSETS),
            "benchmark": BENCHMARK,
            "sha256": _sha256(price_rows),
            "calendar": "Weekday sessions for software demonstration only; not an exchange calendar.",
        },
        "factors": factors,
        "walk_forward": {
            "schema_version": evidence["schema_version"],
            "summary": evidence["summary"],
            "windows": projected_windows,
            "cost_model": evidence["cost_model"],
            "oos_protocol": evidence["oos_protocol"],
        },
        "research_only": True,
        "production_change_allowed": False,
        "automatic_trade_allowed": False,
        "limitations": [
            "All prices and symbols are synthetic and are not market observations.",
            "Quality, growth and value use the existing price-proxy behavior in this demo.",
            "Synthetic walk-forward metrics demonstrate code execution, not expected returns.",
            "No broker, account, order or live-trading interface is used.",
        ],
    }
    evidence_hash = _sha256(evidence)
    payload["walk_forward"]["evidence_sha256"] = evidence_hash
    _write_json(demo_root / "walk_forward_evidence.json", evidence)
    _write_json(demo_root / "latest.json", payload)
    return payload


def healthcheck(root: str | Path | None = None) -> dict[str, Any]:
    demo_root = Path(root) if root is not None else default_demo_root()
    database = demo_root / "demo.duckdb"
    result_path = demo_root / "latest.json"
    checks = {
        "database_exists": database.is_file(),
        "result_exists": result_path.is_file(),
        "result_contract_valid": False,
        "database_read_only_query": False,
        "synthetic_and_research_only": False,
        "dataset_hash_valid": False,
        "evidence_hash_valid": False,
    }
    errors: list[str] = []
    payload: dict[str, Any] = {}
    if checks["result_exists"]:
        try:
            payload = json.loads(result_path.read_text(encoding="utf-8"))
            checks["result_contract_valid"] = (
                payload.get("schema_version") == SCHEMA_VERSION
                and isinstance(payload.get("walk_forward", {}).get("windows"), list)
                and bool(payload["walk_forward"]["windows"])
            )
            checks["synthetic_and_research_only"] = (
                payload.get("dataset", {}).get("synthetic") is True
                and payload.get("research_only") is True
                and payload.get("automatic_trade_allowed") is False
                and payload.get("production_change_allowed") is False
            )
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
            errors.append(f"result:{type(exc).__name__}")
    if checks["database_exists"]:
        try:
            connection = duckdb.connect(str(database), read_only=True)
            try:
                row = connection.execute(
                    "SELECT (SELECT COUNT(*) FROM daily_price), "
                    "(SELECT COUNT(*) FROM demo_metadata WHERE key = 'synthetic' "
                    "AND value = 'true')"
                ).fetchone()
                checks["database_read_only_query"] = bool(
                    row and row[0] > 0 and row[1] == 1
                )
                if checks["database_read_only_query"] and isinstance(payload, dict):
                    cursor = connection.execute(
                        "SELECT date, symbol, open, high, low, close, volume, amount, "
                        "adj_factor, source, quality_score FROM daily_price ORDER BY symbol, date"
                    )
                    columns = [item[0] for item in cursor.description]
                    records = [dict(zip(columns, values)) for values in cursor.fetchall()]
                    expected_hash = payload.get("dataset", {}).get("sha256")
                    checks["dataset_hash_valid"] = (
                        isinstance(expected_hash, str)
                        and _sha256(records) == expected_hash
                    )
            finally:
                connection.close()
        except Exception as exc:
            errors.append(f"database:{type(exc).__name__}")
    evidence_path = demo_root / "walk_forward_evidence.json"
    if isinstance(payload, dict) and evidence_path.is_file():
        try:
            evidence = json.loads(evidence_path.read_text(encoding="utf-8"))
            expected_hash = payload.get("walk_forward", {}).get("evidence_sha256")
            checks["evidence_hash_valid"] = (
                isinstance(expected_hash, str) and _sha256(evidence) == expected_hash
            )
        except (OSError, ValueError, TypeError, AttributeError) as exc:
            errors.append(f"evidence:{type(exc).__name__}")
    if not checks["dataset_hash_valid"]:
        errors.append("DEMO_DATASET_HASH_MISMATCH")
    if not checks["evidence_hash_valid"]:
        errors.append("DEMO_EVIDENCE_HASH_MISMATCH")
    if not checks["result_contract_valid"]:
        errors.append("DEMO_RESULT_INVALID")
    if not checks["database_read_only_query"]:
        errors.append("DEMO_DATABASE_INVALID")
    if not checks["synthetic_and_research_only"]:
        errors.append("DEMO_SAFETY_CONTRACT_INVALID")
    dataset = payload.get("dataset", {}) if isinstance(payload, dict) else {}
    walk_forward = payload.get("walk_forward", {}) if isinstance(payload, dict) else {}
    if not isinstance(dataset, dict):
        dataset = {}
    if not isinstance(walk_forward, dict) or not isinstance(walk_forward.get("windows"), list):
        walk_forward = {"windows": []}
    return {
        "status": "ok" if all(checks.values()) and not errors else "error",
        "mode": "synthetic-research",
        "checks": checks,
        "errors": errors,
        "dataset": dataset.get("id"),
        "walk_forward_windows": len(walk_forward["windows"]),
    }
