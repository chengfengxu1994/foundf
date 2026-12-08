"""Reproducible FoundF / VectorBT / Backtesting.py benchmark harness."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import sys
import time
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Callable

import numpy as np
import pandas as pd

try:
    import psutil
except ImportError:  # Resource metrics are optional outside the benchmark extra.
    psutil = None

from .external_engines import run_backtesting_py, run_vectorbt
try:
    import resource
except ImportError:  # pragma: no cover - Windows uses psutil peak_wset instead.
    resource = None

from .walk_forward import run_walk_forward
from .foundf_adapter import (
    AdapterResult,
    buy_and_hold,
    monthly_equal_weight,
    moving_average_crossover,
    multifactor_weights,
    run_backtest,
)

SCENARIOS = ("buy_and_hold", "moving_average_crossover", "monthly_equal_weight", "multifactor_ranking", "walk_forward_research")
SIZES = {
    "smoke": (2, 20),
    "small": (10, 1_000),
    "medium": (100, 2_000),
    "large": (1_000, 2_000),
}


def synthetic_prices(assets: int, sessions: int) -> tuple[pd.DataFrame, pd.DataFrame]:
    if assets <= 0 or sessions <= 0:
        raise ValueError("assets and sessions must be positive")
    rng = np.random.default_rng(20261207 + assets * 100 + sessions)
    days = pd.bdate_range("2022-01-03", periods=sessions)
    shared = rng.normal(0.0001, 0.004, sessions)
    closes = {}
    opens = {}
    for index in range(assets):
        idiosyncratic = rng.normal(0, 0.007, sessions)
        returns = np.clip(0.0001 + index * 0.000005 + shared + idiosyncratic, -0.08, 0.08)
        close = 100.0 * np.cumprod(1.0 + returns)
        open_price = np.r_[close[0], close[:-1]] * (1.0 + rng.normal(0, 0.001, sessions))
        closes[f"A{index:04d}"] = close
        opens[f"A{index:04d}"] = open_price
    return pd.DataFrame(opens, index=days), pd.DataFrame(closes, index=days)


def scenario_weights(name: str, close: pd.DataFrame):
    if name == "buy_and_hold":
        return buy_and_hold(close)
    if name == "moving_average_crossover":
        return moving_average_crossover(close)
    if name == "monthly_equal_weight":
        return monthly_equal_weight(close)
    if name == "multifactor_ranking":
        return multifactor_weights(close)
    raise ValueError(f"unsupported scenario: {name}")


def _peak_rss_bytes(process: Any) -> int | None:
    if resource is not None:
        scale = 1 if sys.platform == "darwin" else 1024
        return int(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * scale)
    if process is not None:
        memory = process.memory_info()
        peak = getattr(memory, "peak_wset", None)
        return int(peak) if peak is not None else None
    return None


def measure(operation: Callable[[], Any]) -> dict[str, Any]:
    process = psutil.Process() if psutil is not None else None
    start_cpu = process.cpu_times() if process is not None else None
    start = time.perf_counter()
    result = operation()
    elapsed = time.perf_counter() - start
    end_cpu = process.cpu_times() if process is not None else None
    cpu_seconds = (
        (end_cpu.user - start_cpu.user) + (end_cpu.system - start_cpu.system)
        if process is not None else None
    )
    return {
        "result": result,
        "wall_seconds": elapsed,
        "cpu_seconds": cpu_seconds,
        "cpu_percent_of_one_core": (cpu_seconds / elapsed * 100.0) if elapsed > 0 and cpu_seconds is not None else None,
        "peak_rss_bytes": _peak_rss_bytes(process),
    }


def _input_digest(open_prices: pd.DataFrame, close_prices: pd.DataFrame) -> str:
    digest = hashlib.sha256()
    for frame in (open_prices, close_prices):
        digest.update("|".join(map(str, frame.columns)).encode("utf-8"))
        digest.update("|".join(map(str, frame.index)).encode("utf-8"))
        digest.update(np.ascontiguousarray(frame.to_numpy(dtype="<f8")).tobytes())
    return digest.hexdigest()


def _error(exc: Exception) -> dict[str, str]:
    return {"status": "ERROR", "error_type": type(exc).__name__, "detail": str(exc)[:500]}


def _result_record(
    measurement: dict[str, Any], reference: AdapterResult | None = None
) -> dict[str, Any]:
    result = measurement.pop("result")
    nav = result.nav
    orders = result.orders.to_numpy(dtype=float)
    record = {
        "status": "OK",
        **measurement,
        "final_nav": float(nav.iloc[-1]),
        "nav_points": len(nav),
        "total_costs": float(result.costs.sum()),
        "nonzero_order_count": int(np.count_nonzero(np.nan_to_num(orders, nan=0.0))),
        "nav_sha256": hashlib.sha256(
            np.ascontiguousarray(nav.to_numpy(dtype="<f8")).tobytes()
        ).hexdigest(),
        "nav": [float(value) for value in nav],
        "costs": [float(value) for value in result.costs],
    }
    if reference is not None:
        record["max_abs_deviation"] = float((reference.nav - nav).abs().max())
        record["final_nav_deviation"] = float(reference.nav.iloc[-1] - nav.iloc[-1])
        record["total_cost_deviation"] = float(result.costs.sum() - reference.costs.sum())
    return record


def run_scenario(name: str, open_prices: pd.DataFrame, close_prices: pd.DataFrame) -> dict[str, Any]:
    signal = measure(lambda: scenario_weights(name, close_prices))
    weights, rebalance = signal.pop("result")
    results = {}
    try:
        reference_measurement = measure(
            lambda: run_backtest(open_prices, close_prices, weights, rebalance)
        )
        reference_result = reference_measurement["result"]
        shared_orders = reference_result.orders
        results["foundf"] = _result_record(reference_measurement)
    except Exception as exc:
        results["foundf"] = _error(exc)
        shared_orders = None
    engines: dict[str, Callable[[], Any]] = {
        "vectorbt": lambda: run_vectorbt(
            open_prices, close_prices, weights, rebalance, orders=shared_orders,
        ),
    }
    if close_prices.shape[1] == 1:
        engines["backtesting_py"] = lambda: run_backtesting_py(
            open_prices, close_prices, weights, rebalance, orders=shared_orders,
        )
    for engine, operation in engines.items():
        if shared_orders is None:
            results[engine] = {
                "status": "ERROR",
                "error_type": "SHARED_ORDER_GENERATION_FAILED",
                "detail": "See the FoundF result; no external-engine result is claimed.",
            }
            continue
        try:
            results[engine] = _result_record(measure(operation), reference_result)
        except Exception as exc:
            results[engine] = _error(exc)
    if close_prices.shape[1] != 1:
        results["backtesting_py"] = {
            "status": "NOT_APPLICABLE",
            "reason": "Backtesting.py adapter is single-instrument per Backtest; no multi-asset result is claimed.",
        }
    return {
        "scenario": name,
        "assets": close_prices.shape[1],
        "sessions": close_prices.shape[0],
        "signal_computation": signal,
        "results": results,
    }


def _source_evidence() -> dict[str, Any]:
    root = Path(__file__).resolve().parents[1]
    names = [
        "benchmarks/run_benchmark.py", "benchmarks/foundf_adapter.py",
        "benchmarks/external_engines.py", "benchmarks/walk_forward.py",
        "quant_strategy/kernel.py", "backtest_engine/v2/__init__.py",
        "backtest_engine/v2/runner.py", "foundf/metrics.py", "foundf/validation.py",
    ]
    hashes = {
        name: hashlib.sha256((root / name).read_bytes()).hexdigest()
        for name in names
    }
    combined = hashlib.sha256()
    for name, value in hashes.items():
        combined.update(name.encode("utf-8") + b"\0" + value.encode("ascii") + b"\0")
    return {"algorithm": "sha256", "files": hashes, "combined": combined.hexdigest()}


def run_benchmark(size_names: list[str], scenarios: list[str] | None = None) -> dict[str, Any]:
    scenarios = scenarios or list(SCENARIOS)
    started = datetime.now(timezone.utc)
    runs = []
    for size_name in size_names:
        assets, sessions = SIZES[size_name]
        load = measure(lambda: synthetic_prices(assets, sessions))
        open_prices, close_prices = load.pop("result")
        inputs = {
            "assets": assets,
            "sessions": sessions,
            "seed": 20261207 + assets * 100 + sessions,
            "open_close_sha256": _input_digest(open_prices, close_prices),
        }
        for scenario in scenarios:
            if scenario == "walk_forward_research":
                continue
            if scenario in {"buy_and_hold", "moving_average_crossover"} and assets != 1:
                open_one, close_one = open_prices.iloc[:, :1], close_prices.iloc[:, :1]
            else:
                open_one, close_one = open_prices, close_prices
            item = run_scenario(scenario, open_one, close_one)
            item["size"] = size_name
            item["data_loading"] = load
            item["inputs"] = inputs
            runs.append(item)
        if "walk_forward_research" in scenarios:
            try:
                protocol = measure(lambda: run_walk_forward(open_prices, close_prices))
                protocol_result = protocol.pop("result")
                runs.append({
                    **protocol_result,
                    "scenario": "walk_forward_research",
                    "size": size_name,
                    "assets": assets,
                    "sessions": sessions,
                    "data_loading": load,
                    "inputs": inputs,
                    **protocol,
                })
            except Exception as exc:
                insufficient = any(code in str(exc) for code in (
                    "TRAINING_HISTORY_INSUFFICIENT", "WINDOWS_EMPTY",
                    "TEST_EXECUTION_COVERAGE_INSUFFICIENT",
                ))
                runs.append({
                    "scenario": "walk_forward_research",
                    "size": size_name,
                    "assets": assets,
                    "sessions": sessions,
                    "data_loading": load,
                    "inputs": inputs,
                    **({
                        "status": "NOT_APPLICABLE",
                        "reason": "Insufficient sessions for the declared walk-forward protocol.",
                        "detail": str(exc)[:500],
                    } if insufficient else _error(exc)),
                })
    completed = datetime.now(timezone.utc)
    return {
        "schema_version": "foundf.cross_engine_benchmark.v1",
        "started_at": started.isoformat(),
        "generated_at": completed.isoformat(),
        "wall_seconds": (completed - started).total_seconds(),
        "requested_sizes": size_names,
        "requested_scenarios": scenarios,
        "not_run": [
            {"scenario": name, "status": "NOT_RUN", "reason": "Not selected by --scenarios; no result is claimed."}
            for name in SCENARIOS if name not in scenarios
        ],
        "source": _source_evidence(),
        "environment": {
            "python": sys.version,
            "platform": platform.platform(),
            "machine": platform.machine(),
            "processor": platform.processor(),
            "cpu_count": os.cpu_count(),
            "numpy": np.__version__,
            "pandas": pd.__version__,
            "psutil": _version("psutil"),
            "vectorbt": _version("vectorbt"),
            "backtesting": _version("backtesting"),
            "qlib": _version("qlib"),
            "duckdb": _version("duckdb"),
        },
        "measurement_notes": [
            "One process per harness invocation; peak RSS is a process-wide high-water mark, includes imports/shared data, and is not isolated per engine.",
            "CPU percent is user+system CPU time divided by wall time; 100% means one saturated core. It is null when psutil is unavailable.",
            "Each engine receives identical prices, prior-close signals, whole-share orders, next-open execution, initial cash and 17.5 bps on each buy and sell.",
            "Data loading measures deterministic in-memory generation; no disk or network I/O is included except in the DuckDB walk-forward workflow.",
            "Backtesting.py is compared only for single assets. Qlib RollingGen is compared as a window protocol, not as an identical NAV engine.",
            "No performance ordering or investment-return claim is implied by these synthetic inputs.",
        ],
        "runs": runs,
    }


def _version(package: str) -> str | None:
    try:
        module = __import__(package)
        return str(getattr(module, "__version__", "unknown"))
    except ImportError:
        return None


def _json_default(value: Any) -> Any:
    if isinstance(value, (pd.Timestamp, datetime, date)):
        return value.isoformat()
    if isinstance(value, np.generic):
        return value.item()
    if isinstance(value, Path):
        return str(value)
    raise TypeError(f"Unsupported JSON value type: {type(value).__name__}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sizes", default="smoke", help="Comma-separated: smoke,small,medium,large")
    parser.add_argument("--scenarios", default=",".join(SCENARIOS))
    parser.add_argument("--output", type=Path, default=Path("audit/benchmark_results.json"))
    args = parser.parse_args(argv)
    report = run_benchmark(args.sizes.split(","), args.scenarios.split(","))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(report, ensure_ascii=False, indent=2, default=_json_default) + "\n",
        encoding="utf-8",
    )
    errors = sum(
        result.get("status") == "ERROR"
        for run in report["runs"]
        for result in run.get("results", {}).values()
    ) + sum(run.get("status") == "ERROR" for run in report["runs"])
    print(json.dumps({
        "output": str(args.output),
        "runs": len(report["runs"]),
        "errors": errors,
        "environment": report["environment"],
    }, indent=2))
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
