"""Generate a machine-readable audit of every tracked public candidate file."""

from __future__ import annotations

import argparse
import ast
import json
import subprocess
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

STATUSES = {"CHECKED", "VERIFIED", "UNVERIFIED", "NOT_APPLICABLE"}
CODE_SUFFIXES = {".py", ".sh", ".ps1", ".html", ".js", ".css"}
CONFIG_SUFFIXES = {".json", ".yml", ".yaml", ".toml", ".ini", ".cff", ".txt", ".example"}
DOC_SUFFIXES = {".md", ".cff", ".png", ".jpg", ".jpeg", ".gif"}
RESPONSIBILITY = {
    "api/": "HTTP API, authentication, and read-only projections",
    "backtest_engine/": "Point-in-time walk-forward evidence and runner",
    "data_provider/providers/": "External data-provider adapters",
    "data_provider/": "Data validation, scheduling, and evidence routing",
    "data_quality/": "Cross-source data-quality contracts",
    "daily_review/": "Daily review orchestration",
    "deploy/phone/": "Simulation-only device adapters; real accounts are out of scope",
    "deploy/": "Research, backfill, and operational scripts",
    "factor_engine/": "Factor registry and explicit price-proxy factors",
    "foundf_db/": "DuckDB schema, provenance, backup, and runtime state",
    "foundf_demo/": "Isolated synthetic research-demo orchestration",
    "investment_agent/": "Source-learning and failure feedback",
    "investment_behavior/": "Investment-behavior analysis",
    "portfolio_ai/": "Read-only portfolio intelligence projection",
    "portfolio_manager/": "Portfolio, NAV, allocation, and risk calculations",
    "portfolio_optimizer/": "Portfolio optimization",
    "proxy_guard/": "Optional local proxy configuration and escape handling",
    "quant_strategy/": "Factor scoring, allocation, and strategy candidates",
    "research_engine/": "Factor research, IC, and stability analysis",
    "risk_engine/": "Portfolio and instrument risk scoring",
    "scripts/": "Public verification, export, audit, and deployment tools",
    "source_quality_engine/": "Source-quality and reliability assessment",
    "source_registry/": "Source registry and provenance governance",
    "strategy_manager/": "Strategy governance and evidence admission",
    "tests/": "Synthetic regression fixtures and behavior verification",
    "universe_manager/": "Universe construction and membership",
    "user_profile/": "Investor-profile contracts",
    ".github/": "CI, security, dependency, and community automation",
    "docs/": "Project documentation and reviewed public evidence",
    "config/": "Example configuration with no private credentials",
}
SECURITY = {
    "api/": "Public read-only projection; authentication required when enabled; no order routing",
    "data_provider/providers/": "External network boundary; credentials are operator-supplied and optional",
    "deploy/phone/": "Simulation-only external device boundary; no real-account capability",
    "foundf_demo/": "Synthetic isolated data only; no production database or account access",
    "foundf_db/": "Local persistence boundary; writes require explicit paths and writer locks",
    "proxy_guard/": "Local proxy boundary; no embedded credentials or private endpoints",
    "scripts/": "Public-export and diagnostic boundary; secret redaction and positive allowlists",
    "tests/": "Synthetic temporary fixtures; no external side effects",
}
KNOWN_DEFECTS = {
    "quant_strategy/kernel.py": [
        "Legacy score_symbol/_risk_score path still uses unaligned beta; aligned successor helper is not wired into that path."
    ],
    "backtest_engine/v2/runner.py": [
        "Runner preserves the legacy unaligned beta behavior for historical compatibility."
    ],
    "factor_engine/__init__.py": [
        "Several fundamental-looking factors are price/volume proxies, not accounting fundamentals."
    ],
    "portfolio_manager/portfolio_performance.py": [
        "Annualization uses observation counts rather than explicit calendar-duration and short-history gates."
    ],
    "api/main.py": [
        "FastAPI on_event lifecycle hooks are deprecated; migration to lifespan remains open."
    ],
    "data_provider/validator.py": [
        "FUTURE_GRACE_DAYS is declared but not used by the current future-date check."
    ],
    "foundf_demo/synthetic.py": [
        "Synthetic weekday sessions and declared total-return semantics are not real exchange or corporate-action evidence."
    ],
}
DEBT_BY_PREFIX = {
    "deploy/adhoc": "Legacy research implementation; converge through a versioned compatibility adapter.",
    "factor_engine/": "Keep proxy provenance explicit and add independent numerical references.",
    "research_engine/": "Overlapping factor implementations require a versioned shared contract.",
    "portfolio_manager/daily_run.py": "Large orchestration module with hardcoded paths and many responsibilities.",
    "portfolio_manager/returns.py": "Legacy mixed-currency/return paths must remain explicitly untrusted until reconciled.",
    "portfolio_ai/": "Projection is not a substitute for validated investment decisions or execution.",
    "foundf_db/warehouse.py": "Global default warehouse state and read/write connection behavior need careful isolation.",
    "data_provider/providers/": "Recorded-response parser and failure fixtures remain incomplete.",
    "source_registry/": "Source-governance behavior needs more direct regression coverage.",
    "source_quality_engine/": "Source-quality behavior needs more direct regression coverage.",
    "tests/": "Maintain real assertions and platform compatibility; no production fixtures.",
}
EVIDENCE_BY_PREFIX = {
    "foundf/metrics.py": ["tests/test_metrics_reference.py", "tests/test_metrics_properties.py"],
    "foundf/validation.py": ["tests/test_research_protocol.py"],
    "quant_strategy/kernel.py": ["tests/test_factor_kernel.py", "tests/test_metrics_reference.py"],
    "backtest_engine/v2/": ["tests/test_walk_forward.py", "tests/test_research_protocol.py"],
    "benchmarks/": ["tests/test_benchmark_adapter.py", "tests/test_research_protocol.py"],
    "foundf_demo/": ["tests/test_smoke_demo.py", "tests/test_demo_hash_integrity.py"],
    "data_provider/validator.py": ["tests/test_data_validation.py"],
    "scripts/check_public_snapshot.py": ["tests/test_public_snapshot_policy.py"],
}
DUPLICATE_IMPLEMENTATIONS = [
    {
        "area": "factor calculation",
        "paths": ["factor_engine/__init__.py", "quant_strategy/kernel.py", "research_engine/"],
        "action": "Define parity and provenance contracts instead of adding another factor engine.",
    },
    {
        "area": "backtest execution",
        "paths": ["backtest_engine/v2/", "deploy/adhoc_year_backtest.py", "deploy/adhoc_robustness.py"],
        "action": "Preserve legacy results through adapters while converging on the strict evidence engine.",
    },
    {
        "area": "portfolio performance",
        "paths": ["portfolio_manager/returns.py", "portfolio_manager/portfolio_performance.py"],
        "action": "Keep legacy mixed-currency results untrusted and converge on cash-flow-adjusted unit NAV.",
    },
]


def _responsibility(name: str) -> str:
    for prefix, value in RESPONSIBILITY.items():
        if prefix == "portfolio_manager/daily_run.py" and name == prefix:
            return DEBT_BY_PREFIX[prefix]
        if name.startswith(prefix):
            return value
    return "Project build, metadata, or top-level configuration"


def _security(name: str) -> str:
    for prefix, value in SECURITY.items():
        if name.startswith(prefix):
            return value
    return "Public source/configuration only; no embedded credentials or runtime side effects"


def _debt(name: str) -> list[str]:
    debt = []
    for prefix, value in DEBT_BY_PREFIX.items():
        if name.startswith(prefix):
            debt.append(value)
    return debt


def _public_api(tree: ast.AST) -> list[dict[str, Any]]:
    output = []
    for node in getattr(tree, "body", []):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and not node.name.startswith("_"):
            output.append({"name": node.name, "kind": type(node).__name__, "line": node.lineno})
    return output


def _dependencies(tree: ast.AST, path: Path, internal_names: set[str]) -> dict[str, list[str]]:
    internal, external = set(), set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                top = alias.name.split(".")[0]
                (internal if top in internal_names else external).add(alias.name)
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                prefix = "." * node.level + (node.module or "")
                internal.add(prefix)
            elif node.module:
                top = node.module.split(".")[0]
                (internal if top in internal_names else external).add(node.module)
    return {"internal": sorted(internal), "external": sorted(external)}


def _exception_suspects(tree: ast.AST) -> list[int]:
    lines = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.ExceptHandler) or not node.body:
            continue
        first = node.body[0]
        swallowed = (
            len(node.body) == 1
            and isinstance(first, (ast.Pass, ast.Continue))
            or isinstance(first, ast.Return) and first.value is None
        )
        if swallowed:
            lines.append(node.lineno)
    return lines


def _edge(path: str, imported: str, candidates: set[str]) -> str:
    if imported.startswith("."):
        parts = path.split("/")[:-1]
        level = len(imported) - len(imported.lstrip("."))
        remainder = imported[level:]
        if level > 1:
            parts = parts[: max(0, len(parts) - level + 1)]
        module = "/".join([*parts, *remainder.split(".")])
    else:
        module = imported
    if module in candidates:
        return module
    for suffix in (".py", "/__init__.py"):
        if module + suffix in candidates:
            return module + suffix
    return module


def _cycles(graph: dict[str, set[str]]) -> list[list[str]]:
    graph = {node: set(edges) for node, edges in graph.items()}
    index = 0
    indices, lowlinks, stack, on_stack = {}, {}, [], set()
    components = []

    def visit(node: str) -> None:
        nonlocal index
        indices[node] = lowlinks[node] = index
        index += 1
        stack.append(node)
        on_stack.add(node)
        for neighbor in graph.get(node, set()):
            if neighbor not in indices:
                visit(neighbor)
                lowlinks[node] = min(lowlinks[node], lowlinks[neighbor])
            elif neighbor in on_stack:
                lowlinks[node] = min(lowlinks[node], indices[neighbor])
        if lowlinks[node] == indices[node]:
            component = []
            while True:
                member = stack.pop()
                on_stack.remove(member)
                component.append(member)
                if member == node:
                    break
            if len(component) > 1:
                components.append(sorted(component))

    for node in sorted(graph):
        if node not in indices:
            visit(node)
    self_loops = [[node] for node, edges in graph.items() if node in edges]
    return sorted([*components, *self_loops])


def _verification(name: str, coverage: dict[str, Any] | None) -> str:
    if name.startswith(("docs/", "tests/")) or name.endswith((".md", ".png", ".cff")):
        return "NOT_APPLICABLE"
    if coverage is None:
        return "UNVERIFIED"
    summary = coverage.get("summary", coverage)
    return "VERIFIED" if summary.get("covered_lines", 0) > 0 else "UNVERIFIED"


def audit_tree(root: Path, coverage: dict[str, Any] | None = None) -> dict[str, Any]:
    files = sorted(set(
        name for name in subprocess.check_output(
            ["git", "ls-files", "--cached", "--others", "--exclude-standard"], cwd=root, text=True
        ).splitlines()
        if not name.startswith("audit/")
    ))
    internal_names = {name.split("/")[0] for name in files if name.endswith(".py")}
    internal_names.update({Path(name).stem for name in files if name.endswith(".py")})
    internal_names.update({"foundf", "foundf_db", "foundf_demo"})
    entries = []
    graph = {}
    for name in files:
        path = root / name
        suffix = path.suffix.lower()
        entry: dict[str, Any] = {
            "file_path": name,
            "module_responsibility": _responsibility(name),
            "public_api": [],
            "dependencies": {"internal": [], "external": []},
            "test_coverage": (coverage or {}).get("files", {}).get(name, {}).get("summary"),
            "known_defects": list(KNOWN_DEFECTS.get(name, [])),
            "technical_debt": _debt(name),
            "security_boundary": _security(name),
            "numerical_correctness": {
                "status": "NOT_APPLICABLE" if suffix not in CODE_SUFFIXES else "UNVERIFIED",
                "evidence": [],
                "independent_tests": [
                    test for prefix, tests in EVIDENCE_BY_PREFIX.items()
                    if name.startswith(prefix) for test in tests
                ],
            },
            "recommended_action": "Review with the owning module and add meaningful verification before release-critical changes.",
            "verification_status": "CHECKED",
            "source_metrics": {"lines": 0, "long_module": False, "exception_suspects": [], "global_mutable_assignments": []},
        }
        if suffix not in CODE_SUFFIXES | CONFIG_SUFFIXES | DOC_SUFFIXES and name not in {"Dockerfile", "LICENSE", "NOTICE"}:
            entry["verification_status"] = "UNVERIFIED"
            entry["recommended_action"] = "Review unclassified file type and reject unexpected binary artifacts."
            entries.append(entry)
            continue
        if suffix == ".py":
            text = path.read_text(encoding="utf-8")
            tree = ast.parse(text, filename=name)
            entry["public_api"] = _public_api(tree)
            entry["dependencies"] = _dependencies(tree, path.parent, internal_names)
            entry["source_metrics"] = {
                "lines": len(text.splitlines()),
                "long_module": len(text.splitlines()) > 400,
                "exception_suspects": _exception_suspects(tree),
                "global_mutable_assignments": [
                    node.lineno for node in getattr(tree, "body", [])
                    if isinstance(node, (ast.Assign, ast.AnnAssign)) and isinstance(node.value, (ast.Dict, ast.List, ast.Set))
                ],
                "numeric_literals": sum(
                    isinstance(node, ast.Constant) and isinstance(node.value, (int, float))
                    for node in ast.walk(tree)
                ),
            }
            graph[name] = {_edge(name, item, set(files)) for item in entry["dependencies"]["internal"]}
            coverage_summary = entry["test_coverage"] or {}
            entry["verification_status"] = _verification(name, coverage_summary)
            if name in KNOWN_DEFECTS:
                entry["numerical_correctness"]["status"] = "KNOWN_DEFECT"
                entry["recommended_action"] = "Resolve or explicitly version the documented defect while preserving legacy reproducibility."
            elif coverage_summary.get("covered_lines", 0) > 0:
                entry["numerical_correctness"]["status"] = "TESTED_BEHAVIOR_NOT_PROVEN"
                entry["recommended_action"] = "Add independent mathematical references and property-based boundary tests where applicable."
            else:
                entry["numerical_correctness"]["status"] = "UNVERIFIED"
                entry["recommended_action"] = "Add focused real tests or record why verification is not applicable."
        else:
            entry["verification_status"] = _verification(name, entry["test_coverage"])
        entries.append(entry)
    cycles = _cycles(graph)
    try:
        head_sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root, text=True).strip()
    except subprocess.CalledProcessError:
        head_sha = "UNBORN"
    counts = Counter(entry["verification_status"] for entry in entries)
    return {
        "schema_version": "foundf.repository_audit.v1",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "repository": {
            "head_sha": head_sha,
            "candidate_files": len(files),
            "python_files": sum(name.endswith(".py") for name in files),
            "audit_scope": "Every tracked and untracked non-ignored candidate file; audit/ outputs are generated separately.",
        },
        "summary": {
            "status_counts": dict(sorted(counts.items())),
            "import_cycles": len(cycles),
            "long_modules": sum(entry["source_metrics"]["long_module"] for entry in entries),
            "exception_suspects_requiring_review_not_automatic_defects": sum(len(entry["source_metrics"]["exception_suspects"]) for entry in entries),
            "duplicate_implementation_areas": len(DUPLICATE_IMPLEMENTATIONS),
            "coverage_scope": "coverage.json summary is reported per file; static AST analysis is not numerical proof.",
        },
        "files": entries,
        "import_cycles": cycles,
        "duplicate_implementations": DUPLICATE_IMPLEMENTATIONS,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--coverage", type=Path, default=Path("coverage.json"))
    parser.add_argument("--output", type=Path, default=Path("audit/repository_audit.json"))
    parser.add_argument("--fail-on-cycles", action="store_true")
    args = parser.parse_args(argv)
    root = args.root.resolve()
    coverage_path = args.coverage if args.coverage.is_absolute() else root / args.coverage
    coverage = json.loads(coverage_path.read_text(encoding="utf-8")) if coverage_path.is_file() else None
    report = audit_tree(root, coverage)
    output = args.output if args.output.is_absolute() else root / args.output
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"output": str(output), **report["repository"], **report["summary"]}, indent=2))
    return 1 if args.fail_on_cycles and report["import_cycles"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
