"""網頁測試：用 Streamlit AppTest 實際執行 app.py，確認畫面與互動流程。"""

from pathlib import Path

from streamlit.testing.v1 import AppTest

APP = str(Path(__file__).resolve().parents[1] / "src" / "app" / "app.py")
INPUT_SECTIONS = ["1. 營收與成本", "2. 現有人力", "3. 增聘方案", "進階設定：勞健保等雇主負擔倍數"]


def _open() -> AppTest:
    at = AppTest.from_file(APP, default_timeout=30)
    at.run()
    assert not at.exception, at.exception
    return at


def _example(**changes) -> AppTest:
    """切換到作者門市範例，再套用欄位修改。"""
    at = _open()
    at.selectbox[0].set_value("作者門市範例").run()
    for key, value in changes.items():
        at.session_state[key] = value
    if changes:
        at.run()
    assert not at.exception, at.exception
    return at


def _sections(at: AppTest) -> dict[str, bool]:
    return {e.label: e.proto.expanded for e in at.expander if e.label in INPUT_SECTIONS}


def _metric(at: AppTest, label: str) -> str:
    return next(m.value for m in at.metric if m.label == label)


# ---------------------------------------------------------------------------
# 初次開啟：自行輸入數據、區塊收合、欄位空白、顯示引導
# ---------------------------------------------------------------------------
def test_default_is_custom_and_collapsed():
    at = _open()
    assert at.selectbox[0].value == "自行輸入數據"
    sections = _sections(at)
    assert list(sections) == INPUT_SECTIONS
    assert not any(sections.values())


def test_custom_inputs_are_truly_blank():
    at = _open()
    blank = [n for n in at.number_input if n.label not in ("正職倍數", "兼職倍數")]
    assert blank and all(n.value is None for n in blank)
    assert all(n.proto.placeholder for n in blank)
    # 人數還沒填，不會出現逐人欄位
    assert not any("月薪" in n.label or "時薪" in n.label for n in at.number_input)


def test_staff_rows_follow_head_count():
    """填人數後，依人數產生逐人欄位，且都是空白。"""
    at = _open()
    at.session_state["cur_ft_count"] = 3
    at.session_state["cur_pt_count"] = 2
    at.run()
    labels = [n.label for n in at.number_input]
    assert [f"正職 {i} 月薪（元）" for i in (1, 2, 3)] == [x for x in labels if x.endswith("月薪（元）")]
    for i in (1, 2):
        assert f"兼職 {i} 時薪（元）" in labels
        assert f"兼職 {i} 每月時數（小時）" in labels
    rows = [n for n in at.number_input if "正職 " in n.label or "兼職 " in n.label]
    assert all(n.value is None for n in rows)
    assert not any("總工時" in x for x in labels)


def test_guide_shown_when_empty():
    at = _open()
    text = " ".join(m.value for m in at.markdown)
    for words in ["怎麼使用", "1. 營收與成本", "2. 現有人力", "3. 增聘方案",
                  "每工時營業額（SPLH）", "每天要多接幾位客人"]:
        assert words in text
    assert any("作者門市範例" in i.value for i in at.info)
    assert not at.metric


def test_guide_lists_unfinished_sections():
    at = _open()
    for key in ["monthly_revenue", "food_cost_rate", "other_variable_rate", "avg_ticket", "open_days"]:
        at.session_state[key] = 1.0
    at.session_state["cur_ft_count"] = 1  # 填了人數但還沒填月薪：仍算沒填完
    at.run()
    caption = next(c.value for c in at.caption if c.value.startswith("還沒填完的區塊"))
    assert "1. 營收與成本" not in caption
    assert "2. 現有人力" in caption and "3. 增聘方案" in caption


# ---------------------------------------------------------------------------
# 切換案例：範例自動展開，切回自行輸入再收合清空
# ---------------------------------------------------------------------------
def test_example_expands_all_sections_and_shows_results():
    at = _example()
    assert all(_sections(at).values())
    assert _metric(at, "每工時營業額（SPLH）") == "889 元"
    assert _metric(at, "目標每工時營業額") == "944 元"
    assert _metric(at, "預估每月淨利") == "66,511 元"
    assert any("人手剛好" in s.value for s in at.success)


def test_example_fills_each_person():
    at = _example()
    ss = at.session_state
    assert (ss["cur_ft_count"], ss["cur_ft_salary_0"], ss["cur_ft_salary_1"]) == (2, 45_000, 42_000)
    assert ss["cur_pt_count"] == 2
    assert (ss["cur_pt_wage_0"], ss["cur_pt_hours_0"]) == (200, 74)
    assert (ss["cur_pt_wage_1"], ss["cur_pt_hours_1"]) == (200, 35)
    assert (ss["a_ft_count"], ss["a_ft_salary_0"]) == (1, 32_000)
    assert ss["b_pt_count"] == 2
    assert [ss[f"b_pt_hours_{i}"] for i in (0, 1)] == [60, 40]
    assert (ss["c_ft_count"], ss["c_pt_count"], ss["c_pt_hours_0"]) == (1, 1, 40)


def test_example_compares_three_plans():
    table = _example().dataframe[0].value.set_index("項目")
    assert list(table.columns) == ["方案 A（正職 1 人）", "方案 B（兼職 2 人）",
                                   "方案 C（正職 1 人＋兼職 1 人）"]
    assert list(table.loc["新增每月時數"]) == ["176 小時", "100 小時", "216 小時"]
    assert list(table.loc["每小時真實成本"]) == ["218 元", "240 元", "222 元"]
    assert list(table.loc["每月需增加營收"]) == ["63,734 元", "39,834 元", "79,668 元"]
    assert list(table.loc["營收需成長"]) == ["15.6%", "9.7%", "19.4%"]
    assert list(table.loc["每天需多接幾位客人"]) == ["約 17.2 位", "約 10.8 位", "約 21.6 位"]


def test_plan_with_zero_people_is_skipped():
    at = _example(b_pt_count=0)
    table = at.dataframe[0].value
    assert not any(col.startswith("方案 B") for col in table.columns)
    assert any("方案 B 人數為 0" in c.value for c in at.caption)


def test_switch_back_to_custom_collapses_and_clears():
    at = _example()
    at.selectbox[0].set_value("自行輸入數據").run()
    assert not at.exception
    assert not any(_sections(at).values())
    assert at.session_state["monthly_revenue"] is None
    assert not at.metric


# ---------------------------------------------------------------------------
# 建議文字
# ---------------------------------------------------------------------------
def test_surplus_staff_advice():
    at = _example(monthly_revenue=300_000.0)
    assert any("不建議增聘" in e.value for e in at.error)


def test_tight_staff_advice():
    at = _example(monthly_revenue=550_000.0)
    advice = next(w.value for w in at.warning if "可以考慮增聘" in w.value)
    assert "每月約還缺" in advice


def test_losing_money_per_sale():
    at = _example(food_cost_rate=80.0, other_variable_rate=20.0)
    assert any("先不要增聘" in e.value for e in at.error)


def test_without_fixed_cost():
    for blank in (None, 0.0):
        at = _example(monthly_fixed_cost=blank)
        assert _metric(at, "預估每月淨利") == "—"
