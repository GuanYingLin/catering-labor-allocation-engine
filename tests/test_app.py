"""網頁冒煙測試：用 Streamlit AppTest 實際執行 app.py，確認畫面能正常產生。"""

from pathlib import Path

from streamlit.testing.v1 import AppTest

APP = str(Path(__file__).resolve().parents[1] / "src" / "app" / "app.py")


def _run(**changes) -> AppTest:
    at = AppTest.from_file(APP, default_timeout=30)
    at.run()
    for key, value in changes.items():
        at.session_state[key] = value
    if changes:
        at.run()
    assert not at.exception, at.exception
    return at


def _metric(at: AppTest, label: str) -> str:
    return next(m.value for m in at.metric if m.label == label)


def test_example_loads_by_default():
    at = _run()
    assert at.selectbox[0].value == "作者門市範例"
    assert _metric(at, "每工時營業額（SPLH）") == "890 元"
    assert _metric(at, "目標每工時營業額") == "944 元"
    assert _metric(at, "預估每月淨利") == "66,751 元"
    table = at.dataframe[0].value
    assert list(table.iloc[4, 1:]) == ["約 17.2 位", "約 19.0 位"]
    assert any("人手剛好" in s.value for s in at.success)


def test_custom_case_clears_inputs():
    at = AppTest.from_file(APP, default_timeout=30)
    at.run()
    at.selectbox[0].set_value("自行輸入數據").run()
    assert not at.exception
    assert at.session_state["monthly_revenue"] is None
    assert any("請在左側填完所有欄位" in i.value for i in at.info)


def test_surplus_staff_advice():
    at = _run(monthly_revenue=300_000.0)
    assert any("不建議增聘" in e.value for e in at.error)


def test_tight_staff_advice():
    at = _run(monthly_revenue=550_000.0)
    assert any("可以考慮增聘" in w.value for w in at.warning)


def test_losing_money_per_sale():
    at = _run(food_cost_rate=80.0, other_variable_rate=20.0)
    assert any("先不要增聘" in e.value for e in at.error)


def test_without_fixed_cost():
    at = _run(monthly_fixed_cost=0.0)
    assert _metric(at, "預估每月淨利") == "—"
