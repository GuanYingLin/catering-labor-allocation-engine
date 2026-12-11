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


# ---------------------------------------------------------------------------
# 作者門市範例：現況
# ---------------------------------------------------------------------------
def test_labor_cost_and_hours(base):
    # 正職 2 人 × 43,500 × 1.2 ＋ 兼職 200 × 108 × 1.2
    assert base.labor_cost == pytest.approx(104_400 + 25_920)
    assert base.total_hours == 2 * 176 + 108
    assert base.labor_rate == pytest.approx(130_320 / 409_606)


def test_keep_rate(base):
    assert base.keep_rate == pytest.approx(0.99 - 0.3575 - 0.03)


def test_net_profit_66751(base):
    assert round(base.net_profit) == 66_751


def test_current_splh_890(base):
    assert round(base.splh) == 890


def test_target_splh_944(base):
    assert base.hourly_cost == pytest.approx(130_320 / 460)
    assert round(base.target_splh) == 944


def test_status_balanced(base):
    assert base.status == c.STATUS_BALANCED


# ---------------------------------------------------------------------------
# 作者門市範例：增聘方案（同為 176 小時）
# ---------------------------------------------------------------------------
def test_fulltime_option(store, base):
    a = c.hire_fulltime(store, base, 32_000)
    assert a.added_hours == 176
    assert a.added_cost == pytest.approx(38_400)
    assert a.hourly_cost == pytest.approx(218.18, abs=0.01)
    assert a.extra_revenue == pytest.approx(38_400 / 0.6025)
    assert a.growth_rate == pytest.approx(0.1556, abs=0.0001)
    assert a.extra_customers_per_day == pytest.approx(17.24, abs=0.01)
    assert a.profit_if_flat == pytest.approx(base.net_profit - 38_400)


def test_parttime_option_same_hours(store, base):
    b = c.hire_parttime(store, base, 200)
    assert b.added_hours == 176
    assert b.added_cost == pytest.approx(42_240)
    assert b.hourly_cost == pytest.approx(240)
    assert b.growth_rate == pytest.approx(0.1712, abs=0.0001)
    assert b.extra_customers_per_day == pytest.approx(18.96, abs=0.01)


def test_same_hours_gives_same_splh(store, base):
    a = c.hire_fulltime(store, base, 32_000)
    b = c.hire_parttime(store, base, 200)
    assert a.splh_if_flat == pytest.approx(b.splh_if_flat)
    assert a.splh_if_flat == pytest.approx(409_606 / 636)


def test_fixed_cost_does_not_change_threshold(store):
    """房租等固定費用不影響增聘門檻，只影響淨利。"""
    lo = replace(store, monthly_fixed_cost=0)
    hi = replace(store, monthly_fixed_cost=200_000)
    a_lo = c.hire_fulltime(lo, c.evaluate_baseline(lo), 32_000)
    a_hi = c.hire_fulltime(hi, c.evaluate_baseline(hi), 32_000)
    assert a_lo.extra_revenue == pytest.approx(a_hi.extra_revenue)


def test_no_fixed_cost_means_no_profit(store):
    s = replace(store, monthly_fixed_cost=None)
    base = c.evaluate_baseline(s)
    assert base.net_profit is None
    assert c.hire_fulltime(s, base, 32_000).profit_if_flat is None


# ---------------------------------------------------------------------------
# 營業稅
# ---------------------------------------------------------------------------
def test_tax_ratios():
    assert c.tax_keep_ratio(c.TAX_SMALL) == pytest.approx(0.99)
    assert c.tax_keep_ratio(c.TAX_INVOICE) == pytest.approx(1 / 1.05)
    with pytest.raises(ValueError):
        c.tax_keep_ratio("其他")


def test_invoice_tax_raises_threshold(store):
    small = c.hire_fulltime(store, c.evaluate_baseline(store), 32_000)
    s5 = replace(store, tax_type=c.TAX_INVOICE)
    invoice = c.hire_fulltime(s5, c.evaluate_baseline(s5), 32_000)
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
    # 達到目標 SPLH 944 需要的工時 = 409,606 ÷ 944.35
    expected = 460 - 409_606 / base.target_splh
    assert c.hours_over_target(store, base) == pytest.approx(expected)
    assert c.hours_over_target(store, base) > 0


def test_hours_over_target_never_negative(store):
    s = replace(store, monthly_revenue=900_000)
    assert c.hours_over_target(s, c.evaluate_baseline(s)) == 0


# ---------------------------------------------------------------------------
# 極端輸入
# ---------------------------------------------------------------------------
def test_losing_money_on_each_sale(store):
    """每多賣 1 元都在虧時，不給門檻。"""
    s = replace(store, food_cost_rate=0.8, other_variable_rate=0.2)
    base = c.evaluate_baseline(s)
    assert base.keep_rate <= 0
    a = c.hire_fulltime(s, base, 32_000)
    assert a.extra_revenue is None
    assert a.growth_rate is None
    assert a.extra_customers_per_day is None


def test_missing_ticket_or_days(store):
    for s in (replace(store, avg_ticket=0), replace(store, open_days=0)):
        a = c.hire_fulltime(s, c.evaluate_baseline(s), 32_000)
        assert a.extra_revenue is not None
        assert a.extra_customers_per_day is None


def test_zero_staff_and_revenue():
    s = replace(c.example_input(), ft_count=0, pt_monthly_hours=0, monthly_revenue=0)
    base = c.evaluate_baseline(s)
    assert base.total_hours == 0
    assert base.splh == 0
    assert base.target_splh == 0
    a = c.hire_fulltime(s, base, 32_000)
    assert a.growth_rate == 0  # 營業額為 0 時不計算成長率
    assert a.splh_if_flat == 0


def test_multipliers_are_adjustable(store):
    s = replace(store, ft_multiplier=1.3, pt_multiplier=1.15)
    assert c.labor_cost(s) == pytest.approx(2 * 43_500 * 1.3 + 200 * 108 * 1.15)
