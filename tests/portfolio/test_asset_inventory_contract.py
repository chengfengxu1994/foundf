from __future__ import annotations

from portfolio_manager.asset_inventory_contract import validate_asset_inventory


def test_hierarchical_inventory_does_not_double_count_controls():
    payload = {
        "schema_version": "foundf.asset_inventory.v1",
        "confirmation_status": "CONFIRMED",
        "declared_total_asset_cny": 100,
        "asset_tree": {
            "node_id": "TOTAL",
            "amount_cny": 100,
            "children": [
                {"node_id": "CASH", "amount_cny": 40, "classification": "CASH"},
                {
                    "node_id": "FUNDS",
                    "amount_cny": 60,
                    "children": [
                        {
                            "node_id": "F1",
                            "amount_cny": 20,
                            "classification": "FUND",
                        },
                        {
                            "node_id": "F2",
                            "amount_cny": 40,
                            "classification": "FUND",
                        },
                    ],
                },
            ],
        },
    }
    result = validate_asset_inventory(payload)
    assert result["status"] == "READY"
    assert result["tree_total_asset_cny"] == 100
    assert all(row["passed"] for row in result["reconciliation"])


def test_unknown_and_missing_market_fields_block_valuation():
    payload = {
        "schema_version": "foundf.asset_inventory.v1",
        "confirmation_status": "PENDING",
        "declared_total_asset_cny": 50,
        "asset_tree": {
            "node_id": "TOTAL",
            "amount_cny": 50,
            "children": [
                {
                    "node_id": "POSITION",
                    "amount_cny": 30,
                    "classification": "EQUITY",
                    "details": {"quantity": 10, "native_currency": "HKD"},
                },
                {
                    "node_id": "UNKNOWN",
                    "amount_cny": 20,
                    "classification": "UNRESOLVED",
                },
            ],
        },
    }
    result = validate_asset_inventory(payload)
    assert result["status"] == "REVIEW_REQUIRED"
    assert "UNRESOLVED_ASSET_AMOUNT" in result["blockers"]
    assert "PRICE_DATE_MISSING" in result["blockers"]
    assert "INSTRUMENT_ID_MISSING" in result["blockers"]
    assert "FX_RATE_MISSING" in result["blockers"]
