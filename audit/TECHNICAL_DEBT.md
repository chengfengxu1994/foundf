# Technical debt and architecture actions

Generated alongside `repository_audit.json`. Counts below come from the actual AST/coverage audit at the time of generation, not from a hand-written estimate.

## Confirmed defects and boundary fixes

| Area | Evidence | Required action |
| --- | --- | --- |
| Legacy beta | `quant_strategy/kernel.py` and `backtest_engine/v2/runner.py` preserve unaligned stock/benchmark returns | Keep legacy parity; integrate the aligned successor only through a versioned contract with independent numerical tests |
| Proxy fundamentals | `factor_engine/__init__.py` explicitly labels price/volume proxies | Do not describe them as accounting fundamentals; validate real PIT fundamentals separately |
| Annualization | `portfolio_manager/portfolio_performance.py` annualizes from observation count | Add calendar-duration/short-history gates through a superseding API rather than silently changing historical output |
| Deprecated lifecycle | `api/main.py` uses `on_event` startup/shutdown | Complete Issue #5 lifespan migration with startup/cancellation tests |
| Future-date contract | `data_provider/validator.py` declares `FUTURE_GRACE_DAYS` but does not use it | Remove the dead setting or implement a reviewed grace contract and document the behavior |
| Required exports | `scripts/export_public_snapshot.py` reports missing private-source files; `scripts/verify_public_export.py` separately enforces required public files and complete candidate allowlisting | Keep both checks in the release path; do not confuse source staging with final export certification |
| Synthetic evidence | `foundf_demo/synthetic.py` uses weekday sessions and declared total-return semantics | Never present synthetic output as exchange, corporate-action, or strategy-performance evidence |

## Duplicate implementations

1. **Factors:** `factor_engine/`, `quant_strategy/kernel.py`, and `research_engine/` overlap. Establish independent parity/provenance contracts before consolidation.
2. **Backtests:** `backtest_engine/v2/` overlaps with `deploy/adhoc_year_backtest.py` and `deploy/adhoc_robustness.py`. Preserve legacy results through adapters; do not silently replace production calculations.
3. **Portfolio performance:** `portfolio_manager/returns.py` overlaps with `portfolio_manager/portfolio_performance.py`. Legacy mixed-currency results remain untrusted; converge on reconciled unit NAV.

No strongly connected import cycle was found by the static import graph. Dynamic/lazy imports still require runtime review.

## Long modules and orchestration

The audit identifies 39 modules over 400 lines. The largest include:

- `portfolio_manager/daily_run.py` — 1,114 lines; orchestration and hardcoded paths need separation by responsibility.
- `deploy/adhoc_year_backtest.py` — 1,012 lines and currently unverified; retain only through a compatibility adapter.
- `backtest_engine/v2/__init__.py` — 926 lines; PIT, execution, and evidence serialization deserve separately tested contracts.
- `data_provider/scheduler.py` — 893 lines; provider-specific and scheduling concerns need recorded-response coverage.
- `foundf_db/walk_forward_input_store.py` — 890 lines; retain strict manifest/hash gates and split validation from storage where practical.
- `strategy_manager/evolution.py` — 758 lines; governance policy, evidence admission, and observation state need stable interfaces.

Do not split these files solely to reduce line counts. First fix contracts and tests, then extract cohesive responsibilities without changing numerical output.

## Exception and implicit-state review

The audit reports 92 exception sites for manual review, not 92 defects. Review any handler that silently returns `None`, passes, or continues when it could convert a data-quality failure into a normal-looking result. Keep intentional fail-closed/degraded behavior with named error codes and tests.

Global registries, cached engine objects, hardcoded schedules, and provider parameters are also review signals. Mutable defaults must not leak across tests or cause cross-request state sharing.

## Verification gaps

- `adjust_engine`, `daily_review`, `data_quality`, `investment_agent`, `investment_behavior`, `portfolio_optimizer`, and `universe_manager` have no measured execution coverage in the current report.
- Provider adapters and legacy portfolio return/state modules still need independent fixtures and failure-path tests.
- `quant_strategy/daily_candidates.py`, `source_quality_engine`, and `source_registry` need direct tests for data freshness, source failure, and governance behavior.
- `scripts/export_public_snapshot.py` needs a required-file verifier; its missing-source behavior is not sufficient for release certification.

Recommended order: required-export verification → independent numerical references → provider/legacy fixtures → cohesive module extraction. Avoid cosmetic coverage or restructuring without measured benefit.
