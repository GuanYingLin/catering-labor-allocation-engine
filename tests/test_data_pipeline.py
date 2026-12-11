"""資料檔檢查：資料庫內容、CSV 是否齊全，以及專案內沒有真實店名與舊薪資。"""

import sqlite3
import subprocess
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
DB_PATH = ROOT / "data" / "db" / "catering_benchmark.db"
PROCESSED = ROOT / "data" / "processed"

EXPECTED_CSV = [
    "clean_cost_structure_2015_2024.csv",
    "clean_operating_obstacles_2016_2024.csv",
    "clean_minimum_wage_index_2015_2026.csv",
]


@pytest.fixture(scope="module")
def conn():
    assert DB_PATH.exists(), "找不到資料庫，請先執行 python src/etl/build_database.py"
    with sqlite3.connect(DB_PATH) as c:
        yield c


def _count(conn, table: str) -> int:
    return conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]


def test_cost_structure_24_rows(conn):
    assert _count(conn, "fact_cost_structure") == 24


def test_operating_obstacles_45_rows(conn):
    assert _count(conn, "fact_operating_obstacles") == 45


def test_minimum_wage_has_2026(conn):
    df = pd.read_sql_query("SELECT * FROM dim_minimum_wage", conn)
    row = df[df["effective_year"] == 2026].iloc[0]
    assert (row["monthly_wage"], row["hourly_wage"]) == (29_500, 196)


def test_mart_view(conn):
    df = pd.read_sql_query("SELECT * FROM vw_catering_benchmark_mart", conn)
    assert set(df["industry_category"]) == {"餐館業", "飲料店業"}


def test_no_store_tables(conn):
    names = {r[0] for r in conn.execute("SELECT name FROM sqlite_master")}
    assert not any(n.startswith("fact_store") for n in names)


def test_processed_csv_files():
    missing = [f for f in EXPECTED_CSV if not (PROCESSED / f).exists()]
    assert not missing, f"缺少 CSV：{missing}"
    assert not list(PROCESSED.glob("clean_store_*.csv")), "不應再有門市明細 CSV"


def test_no_store_reports_or_docs_tracked():
    """門市原始報表（Excel）與 docs/ 不得被 git 追蹤。"""
    files = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True,
                           text=True, check=True).stdout.splitlines()
    bad = [f for f in files if f.lower().endswith((".xlsx", ".xls")) or f.startswith("docs/")]
    assert not bad, bad
