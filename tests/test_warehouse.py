import pytest

from foundf_db import Warehouse


def test_schema_insert_ignore_replace_and_upsert(tmp_path):
    path = tmp_path / "warehouse.duckdb"
    with Warehouse(path) as warehouse:
        warehouse.init()
        assert warehouse.table_exists("daily_price")
        assert warehouse.view_exists("mv_factor_input")
        warehouse.execute("CREATE TABLE probe (key VARCHAR UNIQUE, value DOUBLE)")
        rows = [{"key": "a", "value": 1.0}, {"key": "b", "value": 2.0}]
        assert warehouse.insert("probe", rows) == 2
        assert warehouse.insert("probe", rows, conflict_strategy="ignore") == 2
        assert warehouse.query("SELECT COUNT(*) AS n FROM probe")[0]["n"] == 2
        warehouse.insert("probe", [{"key": "a", "value": 3.0}], conflict_strategy="replace")
        warehouse.upsert("probe", [{"key": "b", "value": 4.0}], ["key"])
        values = {row["key"]: row["value"] for row in warehouse.query("SELECT * FROM probe")}
        assert values == {"a": 3.0, "b": 4.0}
    with Warehouse(path) as reopened:
        assert reopened.query("SELECT SUM(value) AS total FROM probe")[0]["total"] == 7.0


def test_empty_insert_is_a_noop(tmp_path):
    with Warehouse(tmp_path / "empty.duckdb") as warehouse:
        warehouse.init()
        assert warehouse.insert("daily_price", []) == 0


def test_unknown_conflict_strategy_fails_closed(tmp_path):
    with Warehouse(tmp_path / "invalid.duckdb") as warehouse:
        warehouse.init()
        warehouse.execute("CREATE TABLE probe (key VARCHAR UNIQUE, value DOUBLE)")
        with pytest.raises(ValueError, match="conflict_strategy"):
            warehouse.insert(
                "probe", [{"key": "a", "value": 1.0}], conflict_strategy="ignroe"
            )
        assert warehouse.query("SELECT COUNT(*) AS n FROM probe")[0]["n"] == 0
