"""Read-only backtest comparison projection for the dashboard.

组装 repro bundle（策略回测逐年结果 + 逐笔交易账本 + 日净值序列）、
year_compare 基准对照与 nav_compare 方案C口径摘要。任何输入缺失或损坏时
对应段 fail-closed 为 ``status: BACKTEST_DATA_MISSING``，绝不抛 500。

口径提示：trades.jsonl 的 shares/notional/fee 是 NAV=1 归一口径
（非真实股数），展示层必须标注，避免误读为实盘金额。

逐笔增强（best-effort，失败即缺省不阻塞）：
- ``display_name``：stock_registry.code_name（需只读 DuckDB）
- ``reason``：BUY 取 factor_panels 当期截面因子分（价值/动量/风险），
  SELL 为月末再平衡调出
- ``nav_daily.benchmark``：沪深300 同区间归一净值（需只读 DuckDB）
"""

from __future__ import annotations

import bisect
import csv
import json
from pathlib import Path
from typing import Any

SCHEMA_VERSION = "foundf.backtest_compare.v2"
MISSING = "BACKTEST_DATA_MISSING"
BENCH_SYMBOL = "sh.000300"

# 方案对比（2026-09-11 起）：只展示重大冻结版本 C/D/E 与固定基准
# 标普500、红利低波100，把新旧量化因子放在同一口径下对比。
SCHEME_COMPARE_DEFS = [
    {
        "key": "scheme_c",
        "kind": "scheme",
        "label": "方案C",
        "version": "multifactor_v5_valve_expanded.1",
        "summary": "五桶均衡多因子（价值25%/质量25%/成长20%/动量15%/风险15%），"
                   "池级EP估值时序分位阀门控制总仓位；质量/成长为价格代理。",
        "caliber": "月末调仓·17.5bps/边+5bps印花税·2%偏离闸门·冻结588股",
    },
    {
        "key": "scheme_d",
        "kind": "scheme",
        "label": "方案D",
        "version": "multifactor_v6_scheme_d.1",
        "summary": "方案C的防御化权重（价值25%/质量25%/成长15%/动量10%/风险25%），"
                   "同一EP阀门与执行口径；2026-09-11 起被方案E接管（SUPERSEDED）。",
        "caliber": "与方案C同一研究口径（EP阀门·日内回补近似）",
    },
    {
        "key": "scheme_e",
        "kind": "scheme",
        "label": "方案E",
        "version": "multifactor_v7_scheme_e.1",
        "summary": "价值/风险双核心（各50%，质量/成长/动量归零），v9持仓协方差"
                   "波动阀门：14%目标波动、30%–100%预算、月度加仓最多+10pp、"
                   "单股25%上限超额留现金。现役生产版本。",
        "caliber": "月末调仓·17.5bps/边+5bps印花税·2%偏离闸门（保守不回补）·"
                   "冻结588股；双倍成本口径年化10.32%/Sharpe0.67/回撤-16.44%",
    },
    {
        "key": "sp500",
        "kind": "benchmark",
        "label": "标普500",
        "version": None,
        "summary": "S&P 500 价格指数（USD、不含分红、未换算CNY），FRED主源+Yahoo缺口补齐。",
        "caliber": "基准只读序列",
    },
    {
        "key": "dividend_low_vol_100",
        "kind": "benchmark",
        "label": "红利低波100",
        "version": None,
        "summary": "中证红利低波100全收益指数（CNY），中证指数官方历史。",
        "caliber": "基准只读序列",
    },
]

# 方案特点（含历史最早两版冻结运行版本；仅说明，无对应回测工件进图）。
# 2026-09-11 用户定义：方案 A/B = 最早的两版冻结运行版本。
SCHEME_FEATURES = [
    {
        "label": "方案A",
        "version": "multifactor_v3_sim.5",
        "freeze_date": "2026-08-14",
        "summary": "首版冻结生产：五桶均衡基础多因子（价值25%/质量25%/成长20%/"
                   "动量15%/风险15%），固定现金腿下限25%，2%不调仓缓冲带，"
                   "无仓位阀门。",
    },
    {
        "label": "方案B",
        "version": "multifactor_v5_valve.1",
        "freeze_date": "2026-08-29",
        "summary": "在 A 基础上加入池级 EP 便宜度阀门：候选池 EP 中位对自身 "
                   "1250 交易日时序分位，贵时股票预算降至 30% 下限、便宜时"
                   "放开至满仓（95 股宇宙）。",
    },
    {
        "label": "方案C",
        "version": "multifactor_v5_valve_expanded.1",
        "freeze_date": "2026-09-02",
        "summary": "B 的扩池版：宇宙从 95 股扩到冻结 588 股，价值桶接入 "
                   "daily_basic 真实 EP/BP（缺失回退价格代理），同一 EP 阀门。",
    },
    {
        "label": "方案D",
        "version": "multifactor_v6_scheme_d.1",
        "freeze_date": "2026-09-10",
        "summary": "C 的防御化权重（价值25%/质量25%/成长15%/动量10%/风险25%），"
                   "同一 EP 阀门；2026-09-11 起被方案 E 接管（SUPERSEDED）。",
    },
    {
        "label": "方案E",
        "version": "multifactor_v7_scheme_e.1",
        "freeze_date": "2026-09-11",
        "summary": "价值/风险双核心（各50%，质量/成长/动量归零），v9 持仓协方差"
                   "波动阀门：14% 目标波动、30%–100% 预算、月度加仓最多 +10pp、"
                   "单股 25% 上限超额留现金。现役生产版本。",
    },
]


def _nav_map(nav_points: Any) -> dict[str, float]:
    """[[date, nav], ...] → {date: nav}；畸形输入返回空。"""

    out: dict[str, float] = {}
    if not isinstance(nav_points, list):
        return out
    for point in nav_points:
        if (
            isinstance(point, (list, tuple))
            and len(point) == 2
            and isinstance(point[1], (int, float))
        ):
            out[str(point[0])] = float(point[1])
    return out


def _load_json(path: Path) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    try:
        with path.open(encoding="utf-8") as handle:
            data = json.load(handle)
    except (json.JSONDecodeError, OSError):
        return None
    return data if isinstance(data, dict) else None


def _load_manifest(bundle_dir: Path) -> dict[str, Any]:
    raw = _load_json(bundle_dir / "manifest.json")
    if raw is None:
        return {"status": MISSING}
    hashes = raw.get("data_snapshot_hash") or {}
    return {
        "status": "OK",
        "generated_at": raw.get("generated_at"),
        "git_commit": raw.get("git_commit"),
        "strategy_spec_id": raw.get("strategy_spec_id"),
        "universe_size": raw.get("universe_size"),
        "rebalance_periods": raw.get("rebalance_periods"),
        "trade_records": raw.get("trade_records"),
        "config": raw.get("config") or {},
        "results": raw.get("results") or {},
        "prices_hash_short": str(hashes.get("prices_hash") or "")[:12],
        "code_hash_short": str(raw.get("code_hash") or "")[:12],
    }


def _load_year_compare(reports_root: Path) -> dict[str, Any]:
    """优先读2015起方案C kernel对照；兼容legacy与旧2022文件。"""
    directory = reports_root / "adhoc_backtest"
    candidates = sorted(directory.glob("year_compare_kernel_2015_*.json")) \
        if directory.is_dir() else []
    if not candidates and directory.is_dir():
        candidates = sorted(directory.glob("year_compare_2015_*.json"))
    if not candidates and directory.is_dir():
        candidates = sorted(directory.glob("year_compare_2022_*.json"))
    raw = _load_json(candidates[-1]) if candidates else None
    if raw is None:
        return {"status": MISSING}
    return {
        "status": "OK",
        "source_file": candidates[-1].name,
        "mode": raw.get("mode"),
        "disclaimer": raw.get("disclaimer"),
        "universe_size": raw.get("universe_size"),
        "cost_bps_per_side": raw.get("cost_bps_per_side"),
        "rebalance": raw.get("rebalance"),
        "evaluation_start_year": raw.get("evaluation_start_year"),
        "evaluation_end_year": raw.get("evaluation_end_year"),
        "strategy": raw.get("strategy") or {},
        "csi300": raw.get("csi300") or {},
        "sp500": raw.get("sp500") or {},
        "dividend_low_vol_100": raw.get("dividend_low_vol_100") or {},
        "free_cash_flow": raw.get("free_cash_flow") or {},
        "benchmark_metadata": raw.get("benchmark_metadata") or {},
        "series_base_dates": raw.get("series_base_dates") or {},
        "period_summary": raw.get("period_summary") or {},
        "risk_free_metadata": raw.get("risk_free_metadata") or {},
        "rate_regime_shadow": raw.get("rate_regime_shadow") or {},
        "nav_end": raw.get("nav_end") or {},
    }


def _load_factor_panels(bundle_dir: Path) -> dict[str, dict[str, dict[str, Any]]]:
    """factor_panels.jsonl → {panel_date: {symbol: record}}；缺失返回空。"""

    path = bundle_dir / "factor_panels.jsonl"
    panels: dict[str, dict[str, dict[str, Any]]] = {}
    if not path.is_file():
        return panels
    try:
        with path.open(encoding="utf-8") as handle:
            for line in handle:
                line = line.strip()
                if not line:
                    continue
                panel = json.loads(line)
                date = str(panel.get("date") or "")
                if not date:
                    continue
                panels[date] = {
                    str(r.get("symbol")): r
                    for r in (panel.get("records") or [])
                    if r.get("symbol")
                }
    except (json.JSONDecodeError, OSError):
        return {}
    return panels


def _trade_reason(
    trade: dict[str, Any],
    panel_dates: list[str],
    panels: dict[str, dict[str, dict[str, Any]]],
) -> str | None:
    """生成单笔交易原因；BUY 取当期截面因子分，SELL 为调出。"""

    if not panel_dates:
        return None
    exec_date = str(trade.get("exec_date") or "")
    # 调仓执行日 = 打分日 T+1：取不晚于执行日的最近一期面板
    idx = bisect.bisect_right(panel_dates, exec_date) - 1
    if idx < 0:
        return None
    panel = panels.get(panel_dates[idx]) or {}
    if trade.get("side") == "SELL":
        return f"月末再平衡调出（{panel_dates[idx]} 期跌出持仓）"
    record = panel.get(str(trade.get("symbol")))
    if not record:
        return None
    def fmt(key: str) -> str:
        value = record.get(key)
        return f"{float(value):.2f}" if isinstance(value, (int, float)) else "—"
    return (f"综合 {fmt('composite')} · 价值 {fmt('value_score')}"
            f" · 动量分位 {fmt('mom_rank')} · 风险 {fmt('risk_score')}")


def _load_names(db_path: Path | None, symbols: set[str]) -> dict[str, str]:
    """stock_registry 查股票名称；DB 不可用返回空（best-effort）。"""

    if db_path is None or not symbols:
        return {}
    try:
        import duckdb
        conn = duckdb.connect(str(db_path), read_only=True)
        try:
            rows = conn.execute(
                "SELECT symbol, code_name FROM stock_registry "
                "WHERE symbol IN (SELECT unnest(?::VARCHAR[]))",
                [sorted(symbols)],
            ).fetchall()
        finally:
            conn.close()
    except Exception:
        return {}
    return {str(s): str(n) for s, n in rows if n}


def _load_benchmark(db_path: Path | None,
                    dates: list[str]) -> dict[str, Any]:
    """沪深300 同区间归一净值，按策略交易日对齐（前向填充）。"""

    if db_path is None or not dates:
        return {"status": MISSING, "series": []}
    try:
        import duckdb
        conn = duckdb.connect(str(db_path), read_only=True)
        try:
            rows = conn.execute(
                "SELECT CAST(date AS VARCHAR) AS d, close FROM daily_price "
                "WHERE symbol = ? AND date BETWEEN ? AND ? ORDER BY date",
                [BENCH_SYMBOL, dates[0], dates[-1]],
            ).fetchall()
        finally:
            conn.close()
    except Exception:
        return {"status": MISSING, "series": []}
    if not rows:
        return {"status": MISSING, "series": []}
    close_by_date = {str(d): float(c) for d, c in rows if c}
    bench_dates = sorted(close_by_date)
    if not bench_dates:
        return {"status": MISSING, "series": []}
    base = close_by_date[bench_dates[0]]
    series: list[dict[str, Any]] = []
    last: float | None = None
    for d in dates:
        idx = bisect.bisect_right(bench_dates, d) - 1
        if idx >= 0:
            last = close_by_date[bench_dates[idx]] / base
        series.append({"date": d, "nav": last})
    return {"status": "OK", "symbol": BENCH_SYMBOL, "series": series}


def _load_trades(bundle_dir: Path, db_path: Path | None) -> dict[str, Any]:
    path = bundle_dir / "trades.jsonl"
    if not path.is_file():
        return {"status": MISSING, "records": []}
    records: list[dict[str, Any]] = []
    try:
        with path.open(encoding="utf-8") as handle:
            for line in handle:
                line = line.strip()
                if not line:
                    continue
                row = json.loads(line)
                records.append({
                    "exec_date": row.get("exec_date"),
                    "symbol": row.get("symbol"),
                    "side": row.get("side"),
                    "shares": row.get("shares"),
                    "price": row.get("price"),
                    "notional": row.get("notional"),
                    "fee": row.get("fee"),
                    "price_source": row.get("price_source"),
                })
    except (json.JSONDecodeError, OSError):
        return {"status": MISSING, "records": []}

    panels = _load_factor_panels(bundle_dir)
    panel_dates = sorted(panels)
    names = _load_names(db_path, {str(r["symbol"]) for r in records if r["symbol"]})
    for record in records:
        record["display_name"] = names.get(str(record["symbol"]))
        record["reason"] = _trade_reason(record, panel_dates, panels)
    return {
        "status": "OK",
        "caliber": "NAV=1 归一口径（shares/notional/fee 非真实股数金额）",
        "count": len(records),
        "records": records,
    }


def _load_nav_daily(bundle_dir: Path) -> dict[str, Any]:
    path = bundle_dir / "nav_daily.csv"
    if not path.is_file():
        return {"status": MISSING, "series": []}
    series: list[dict[str, Any]] = []
    try:
        with path.open(encoding="utf-8", newline="") as handle:
            for row in csv.DictReader(handle):
                try:
                    series.append({"date": row["date"], "nav": float(row["nav"])})
                except (KeyError, TypeError, ValueError):
                    continue
    except OSError:
        return {"status": MISSING, "series": []}
    if not series:
        return {"status": MISSING, "series": []}
    return {"status": "OK", "count": len(series), "series": series}


def _load_nav_compare(reports_root: Path) -> dict[str, Any]:
    raw = _load_json(reports_root / "nav_compare" / "summary.json")
    if raw is None:
        return {"status": MISSING}
    return {
        "status": "OK",
        "generated_at": raw.get("generated_at"),
        "base_date": raw.get("base_date"),
        "latest": raw.get("latest"),
        "total_return_since_base": raw.get("total_return_since_base") or {},
        "benchmark_metadata": raw.get("benchmark_metadata") or {},
        "series_base_dates": raw.get("series_base_dates") or {},
        "sim_live": raw.get("sim_live") or {},
        "caliber": raw.get("caliber"),
    }


def _load_current_risk_free(db_path: Path | None) -> dict[str, Any]:
    """Best-effort latest public CNY curve points for freshness display."""

    if db_path is None or not db_path.is_file():
        return {"status": MISSING}
    try:
        import duckdb

        connection = duckdb.connect(str(db_path), read_only=True)
        try:
            rows = connection.execute(
                "SELECT tenor, date, yield_pct, source, fetched_at "
                "FROM risk_free_curve_daily "
                "WHERE currency='CNY' AND tenor IN ('3M', '10Y') "
                "QUALIFY ROW_NUMBER() OVER (PARTITION BY tenor ORDER BY date DESC)=1 "
                "ORDER BY tenor"
            ).fetchall()
        finally:
            connection.close()
    except Exception:
        return {"status": MISSING}
    points = {
        str(tenor): {
            "date": str(day),
            "yield_pct": float(value),
            "source": source,
            "fetched_at": fetched_at.isoformat() if fetched_at else None,
        }
        for tenor, day, value, source, fetched_at in rows
    }
    return {"status": "OK", "currency": "CNY", "points": points} \
        if {"3M", "10Y"}.issubset(points) else {"status": MISSING}


# 方案对比评价窗口起点：所有对象净值统一在 2015 首个交易日归一为 1.0。
SCHEME_EVALUATION_BASE = "2015-01-01"


def _load_scheme_compare(reports_root: Path) -> dict[str, Any]:
    """重大版本方案对比：C/D/E + 标普500 + 红利低波100。

    数据源（任一缺失仅影响对应对象，fail-closed 逐对象标注）：
    - 方案C：year_compare 统计 + nav_series.json 的 strategy_v5_valve 日净值
    - 方案D：scheme_d_nav_v1.json（补跑，与原权重研究复现一致）
    - 方案E：scheme_e_full_backtest_v1.json（基础成本口径，双倍成本注入口径说明）
    - 基准：nav_series.json 日净值 + year_compare 统计
    净值按合并交易日轴对齐，缺数据的日记 null（前端断点不连线）。
    """

    nav_series = _load_json(reports_root / "nav_compare" / "nav_series.json")
    year_compare = _load_year_compare(reports_root)
    scheme_d = _load_json(reports_root / "adhoc_backtest" / "scheme_d_nav_v1.json")
    scheme_e = _load_json(
        reports_root / "adhoc_backtest" / "scheme_e_full_backtest_v1.json"
    )

    nav_days = [str(d) for d in (nav_series or {}).get("days") or []]
    nav_maps: dict[str, dict[str, float]] = {}
    if nav_series:
        series = nav_series.get("series") or {}
        for key in ("strategy_v5_valve", "sp500", "dividend_low_vol_100"):
            values = series.get(key) or []
            nav_maps[key] = {
                d: float(v)
                for d, v in zip(nav_days, values)
                if isinstance(v, (int, float))
            }
    source_map = {
        "scheme_c": "strategy_v5_valve",
        "sp500": "sp500",
        "dividend_low_vol_100": "dividend_low_vol_100",
    }
    d_nav = _nav_map((scheme_d or {}).get("nav"))
    e_base = (scheme_e or {}).get("results", {}).get("base") or {}
    e_nav = _nav_map(e_base.get("nav"))

    day_set = set(nav_days) | set(d_nav) | set(e_nav)
    raw_base = str((nav_series or {}).get("base_date") or SCHEME_EVALUATION_BASE)
    # 砍掉评价窗口前的建仓/预热段，与收益总览评价区间对齐；
    # 方案D/E 工件净值本身已从 2015 首个交易日归一（=1.0）。
    base_date = max(raw_base, SCHEME_EVALUATION_BASE)
    days = sorted(d for d in day_set if d >= base_date)

    stats_map = {
        "scheme_c": (
            (year_compare.get("period_summary") or {}).get("strategy"),
            year_compare.get("strategy"),
        ),
        "scheme_d": (
            (scheme_d or {}).get("full_period"),
            (scheme_d or {}).get("annual"),
        ),
        "scheme_e": (
            e_base.get("full_period"),
            e_base.get("annual"),
        ),
        "sp500": (
            (year_compare.get("period_summary") or {}).get("sp500"),
            year_compare.get("sp500"),
        ),
        "dividend_low_vol_100": (
            (year_compare.get("period_summary") or {}).get("dividend_low_vol_100"),
            year_compare.get("dividend_low_vol_100"),
        ),
    }
    nav_map_by_key = {
        "scheme_c": nav_maps.get("strategy_v5_valve", {}),
        "scheme_d": d_nav,
        "scheme_e": e_nav,
        "sp500": nav_maps.get("sp500", {}),
        "dividend_low_vol_100": nav_maps.get("dividend_low_vol_100", {}),
    }
    objects: list[dict[str, Any]] = []
    for definition in SCHEME_COMPARE_DEFS:
        key = definition["key"]
        full_period, annual = stats_map[key]
        nav = nav_map_by_key[key]
        # 统一在评价窗口起点归一为 1.0：方案D/E 工件净值已从 2015 首个
        # 交易日归一，此处对 nav_series 曲线（基期 2014-12-31）兜底对齐。
        raw_nav = [nav.get(d) for d in days]
        anchor = next((v for v in raw_nav if v), None)
        nav_values = (
            [None if v is None else v / anchor for v in raw_nav]
            if anchor else raw_nav
        )
        objects.append({
            **definition,
            "status": "OK" if isinstance(full_period, dict)
                      and full_period.get("status") == "OK" else MISSING,
            "nav_status": "OK" if nav else MISSING,
            "full_period": full_period if isinstance(full_period, dict) else None,
            "annual": annual if isinstance(annual, dict) else None,
            "nav": nav_values,
        })
    ok_count = sum(o["status"] == "OK" for o in objects)
    return {
        "schema": "foundf.scheme_compare/v1",
        "status": "OK" if ok_count else MISSING,
        "base_date": base_date,
        "latest": max(days) if days else None,
        "days": days,
        "objects": objects,
        "scheme_features": SCHEME_FEATURES,
        "notes": [
            "方案C/D/E 为同一冻结 588 股宇宙的历史研究回测，非真实盘收益；"
            "窗口全部可见且存在幸存者偏差。",
            "净值统一在 2015 评价窗口首个交易日归一为 1.0，与收益总览的"
            "评价区间一致；2014 建仓预热段不进入净值序列。",
            "方案E 展示基础成本口径，双倍成本口径为年化10.32%/Sharpe0.67/"
            "回撤-16.44%；方案D 与 C 为 EP 阀门口径，E 为 v9 阀门口径。",
            "基准标普500为 USD 价格指数（未换算 CNY、不含分红），红利低波100为"
            "中证全收益指数；口径不同仅作参照。",
            "Sharpe 动态国债列：动态Sharpe使用3个月中债国债收益率曲线，"
            "rf0 与 rf2% 为固定对照口径。",
        ],
    }


def build_backtest_compare(
    reports_root: Path | str = Path("reports"),
    db_path: Path | str | None = None,
) -> dict[str, Any]:
    """组装回测对比投影；manifest 与 trades 任一缺失则 decision_ready=false。

    db_path 仅用于 best-effort 的名称与沪深300 基准序列补全（只读连接），
    缺席或故障不影响主体数据。
    """

    reports_root = Path(reports_root)
    db = Path(db_path) if db_path else None
    bundle_dir = reports_root / "adhoc_backtest" / "repro_bundle"
    manifest = _load_manifest(bundle_dir)
    trades = _load_trades(bundle_dir, db)
    nav_daily = _load_nav_daily(bundle_dir)
    if nav_daily["status"] == "OK":
        dates = [row["date"] for row in nav_daily["series"]]
        nav_daily["benchmark"] = _load_benchmark(db, dates)
    else:
        nav_daily["benchmark"] = {"status": MISSING, "series": []}
    year_compare = _load_year_compare(reports_root)
    nav_compare = _load_nav_compare(reports_root)
    scheme_compare = _load_scheme_compare(reports_root)
    risk_free_current = _load_current_risk_free(db)
    ready = manifest["status"] == "OK" and trades["status"] == "OK"
    return {
        "schema_version": SCHEMA_VERSION,
        "status": "OK" if ready else MISSING,
        "decision_ready": ready,
        "manifest": manifest,
        "year_compare": year_compare,
        "scheme_compare": scheme_compare,
        "nav_daily": nav_daily,
        "trades": trades,
        "nav_compare": nav_compare,
        "risk_free_current": risk_free_current,
    }
