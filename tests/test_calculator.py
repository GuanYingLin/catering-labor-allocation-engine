"""calculator.py 公式測試：以作者門市範例為驗收基準。"""

from dataclasses import replace

import pytest

import calculator as c


@pytest.fixture
def store() -> c.StoreInput:
    return c.example_input()


@pytest.fixture
def base(store) -> c.Baseline:
    return c.evaluate_baseline(store)


@pytest.fixture
def plans() -> dict[str, c.HirePlan]:
    return c.example_plans()


# ---------------------------------------------------------------------------
# 作者門市範例：現況（逐人加總）
# ---------------------------------------------------------------------------
def test_labor_cost_sums_each_person(base):
    # 正職 45,000 ＋ 42,000，× 1.2；兼職 200 × 74 ＋ 200 × 35，× 1.2
    assert base.labor_cost == pytest.approx(87_000 * 1.2 + 200 * 109 * 1.2)
    assert base.labor_cost == pytest.approx(130_560)


def test_hours_sum_each_person(base):
    assert base.total_hours == 2 * 176 + 74 + 35


def test_keep_rate(base):
    assert base.keep_rate == pytest.approx(0.99 - 0.3575 - 0.03)


def test_net_profit(base):
    assert round(base.net_profit) == 66_511


def test_current_splh(base):
    assert base.splh == pytest.approx(409_606 / 461)
    assert round(base.splh) == 889


def test_target_splh(base):
    assert base.hourly_cost == pytest.approx(130_560 / 461)
    assert round(base.target_splh) == 944


def test_status_balanced(base):
    assert base.status == c.STATUS_BALANCED


def test_different_wages_per_person(store):
    s = replace(store, ft_salaries=(50_000, 30_000, 30_000), pt_staff=((190, 50), (220, 10)))
    assert c.labor_cost(s) == pytest.approx(110_000 * 1.2 + (190 * 50 + 220 * 10) * 1.2)
    assert c.total_hours(s) == 3 * 176 + 60


# ---------------------------------------------------------------------------
# 作者門市範例：A／B／C 三方案
# ---------------------------------------------------------------------------
def test_plan_a_fulltime_only(store, base, plans):
    a = c.evaluate_plan(store, base, plans["A"])
    assert plans["A"].describe() == "正職 1 人"
    assert a.added_hours == 176
    assert a.added_cost == pytest.approx(38_400)
    assert a.hourly_cost == pytest.approx(218.18, abs=0.01)
    assert a.extra_revenue == pytest.approx(38_400 / 0.6025)
    assert a.growth_rate == pytest.approx(0.1556, abs=0.0001)
    assert a.extra_customers_per_day == pytest.approx(17.24, abs=0.01)
    assert a.profit_if_flat == pytest.approx(base.net_profit - 38_400)


def test_plan_b_parttime_only(store, base, plans):
    b = c.evaluate_plan(store, base, plans["B"])
    assert plans["B"].describe() == "兼職 2 人"
    assert b.added_hours == 100  # 60 ＋ 40 小時
    assert b.added_cost == pytest.approx(24_000)
    assert b.hourly_cost == pytest.approx(240)
    assert b.growth_rate == pytest.approx(0.0972, abs=0.0001)
    assert b.extra_customers_per_day == pytest.approx(10.78, abs=0.01)


def test_plan_c_mixed(store, base, plans):
    m = c.evaluate_plan(store, base, plans["C"])
    assert plans["C"].describe() == "正職 1 人＋兼職 1 人"
    assert m.added_hours == 216  # 176 ＋ 40 小時
    assert m.added_cost == pytest.approx(38_400 + 9_600)
    assert m.hourly_cost == pytest.approx(222.22, abs=0.01)
    assert m.growth_rate == pytest.approx(0.1945, abs=0.0001)
    assert m.extra_customers_per_day == pytest.approx(21.55, abs=0.01)


def test_mixed_equals_sum_of_parts(store, base):
    """混合方案的成本與時數 ＝ 正職部分 ＋ 兼職部分。"""
    ft = c.evaluate_plan(store, base, c.HirePlan(ft_salaries=(32_000,)))
    pt = c.evaluate_plan(store, base, c.HirePlan(pt_staff=((200, 40),)))
    mix = c.evaluate_plan(store, base, c.HirePlan((32_000,), ((200, 40),)))
    assert mix.added_cost == pytest.approx(ft.added_cost + pt.added_cost)
    assert mix.added_hours == ft.added_hours + pt.added_hours
    assert mix.extra_revenue == pytest.approx(ft.extra_revenue + pt.extra_revenue)


def test_splh_if_flat_depends_on_added_hours(store, base, plans):
    for name, hours in [("A", 176), ("B", 100), ("C", 216)]:
        o = c.evaluate_plan(store, base, plans[name])
        assert o.splh_if_flat == pytest.approx(409_606 / (461 + hours))


def test_empty_plan(store, base):
    plan = c.HirePlan()
    assert plan.is_empty and plan.describe() == "未設定"
    o = c.evaluate_plan(store, base, plan)
    assert o.added_cost == 0 and o.added_hours == 0 and o.hourly_cost == 0


def test_fixed_cost_does_not_change_threshold(store, plans):
    """房租等固定費用不影響增聘門檻，只影響淨利。"""
    lo = replace(store, monthly_fixed_cost=0)
    hi = replace(store, monthly_fixed_cost=200_000)
    a_lo = c.evaluate_plan(lo, c.evaluate_baseline(lo), plans["A"])
    a_hi = c.evaluate_plan(hi, c.evaluate_baseline(hi), plans["A"])
    assert a_lo.extra_revenue == pytest.approx(a_hi.extra_revenue)


def test_no_fixed_cost_means_no_profit(store, plans):
    s = replace(store, monthly_fixed_cost=None)
    base = c.evaluate_baseline(s)
    assert base.net_profit is None
    assert c.evaluate_plan(s, base, plans["A"]).profit_if_flat is None


# ---------------------------------------------------------------------------
# 營業稅
# ---------------------------------------------------------------------------
def test_tax_ratios():
    assert c.tax_keep_ratio(c.TAX_SMALL) == pytest.approx(0.99)
    assert c.tax_keep_ratio(c.TAX_INVOICE) == pytest.approx(1 / 1.05)
    with pytest.raises(ValueError):
        c.tax_keep_ratio("其他")


def test_invoice_tax_raises_threshold(store, plans):
    small = c.evaluate_plan(store, c.evaluate_baseline(store), plans["A"])
    s5 = replace(store, tax_type=c.TAX_INVOICE)
    invoice = c.evaluate_plan(s5, c.evaluate_baseline(s5), plans["A"])
    assert invoice.extra_revenue > small.extra_revenue
    assert invoice.extra_revenue == pytest.approx(38_400 / (1 / 1.05 - 0.3575 - 0.03))


# ---------------------------------------------------------------------------
# 人力狀態與排班
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("splh, expected", [
    (850, c.STATUS_SURPLUS),  # 低於目標 10% 以上
    (950, c.STATUS_BALANCED),
    (1_000, c.STATUS_BALANCED),
    (1_050, c.STATUS_BALANCED),
    (1_150, c.STATUS_TIGHT),  # 高於目標 10% 以上
])
def test_classify(splh, expected):
    assert c.classify(splh, 1_000) == expected


def test_hours_over_target(store, base):
    expected = 461 - 409_606 / base.target_splh
    assert c.hours_over_target(store, base) == pytest.approx(expected)
    assert c.hours_short_of_target(store, base) == 0


def test_hours_short_of_target_when_busy(store):
    s = replace(store, monthly_revenue=600_000)
    base = c.evaluate_baseline(s)
    assert base.status == c.STATUS_TIGHT
    assert c.hours_short_of_target(s, base) == pytest.approx(600_000 / base.target_splh - 461)
    assert c.hours_over_target(s, base) == 0


# ---------------------------------------------------------------------------
# 極端輸入
# ---------------------------------------------------------------------------
def test_losing_money_on_each_sale(store, plans):
    """每多賣 1 元都在虧時，不給門檻。"""
    s = replace(store, food_cost_rate=0.8, other_variable_rate=0.2)
    base = c.evaluate_baseline(s)
    assert base.keep_rate <= 0
    a = c.evaluate_plan(s, base, plans["A"])
    assert a.extra_revenue is None
    assert a.growth_rate is None
    assert a.extra_customers_per_day is None


def test_missing_ticket_or_days(store, plans):
    for s in (replace(store, avg_ticket=0), replace(store, open_days=0)):
        a = c.evaluate_plan(s, c.evaluate_baseline(s), plans["A"])
        assert a.extra_revenue is not None
        assert a.extra_customers_per_day is None


def test_zero_staff_and_revenue(plans):
    s = replace(c.example_input(), ft_salaries=(), pt_staff=(), monthly_revenue=0)
    base = c.evaluate_baseline(s)
    assert base.total_hours == 0
    assert base.splh == 0
    assert base.target_splh == 0
    a = c.evaluate_plan(s, base, plans["A"])
    assert a.growth_rate == 0  # 營業額為 0 時不計算成長率
    assert a.splh_if_flat == 0


def test_multipliers_are_adjustable(store):
    s = replace(store, ft_multiplier=1.3, pt_multiplier=1.15)
    assert c.labor_cost(s) == pytest.approx(87_000 * 1.3 + 200 * 109 * 1.15)
