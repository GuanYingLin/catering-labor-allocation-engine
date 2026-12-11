"""
增聘試算的計算公式（不含任何畫面程式，方便單獨測試）。

所有金額單位為新臺幣元，比率以小數表示（0.30 = 30%）。

核心觀念：
- 每工時營業額（SPLH）＝ 月營業額 ÷ 每月總工時
- 目標 SPLH ＝ 每小時真實人事成本 ÷ 目標人事成本率
- 每多賣 1 元能留下的錢 ＝ 扣掉營業稅後的比例 − 食材成本率 − 其他變動成本率
- 增聘後要多做的營業額 ＝ 新增人事成本 ÷ 每多賣 1 元能留下的錢
- 人事成本與工時都逐人加總：正職每人每月 176 小時，兼職依各自的每月時數
  （房租、水電等固定費用不管增不增聘都一樣，所以不影響這個門檻）
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

# ---------------------------------------------------------------------------
# 固定參數
# ---------------------------------------------------------------------------
FT_MONTHLY_HOURS = 176  # 正職每月工時：每週 40 小時 × 4.4 週
FT_MULTIPLIER = 1.20  # 正職雇主法定負擔（勞保、就保、健保、勞退 6%、職保），2026 年約 19.8%
PT_MULTIPLIER = 1.20  # 兼職雇主法定負擔：依投保方式約 1.16–1.26，取 1.20
SPLH_BAND = 0.10  # 現有 SPLH 在目標 ±10% 內視為「人力剛好」

TAX_SMALL = "免用統一發票（1%）"
TAX_INVOICE = "使用統一發票（5%）"
TAX_OPTIONS = (TAX_SMALL, TAX_INVOICE)

TAX_NOTE = (
    "免用統一發票（小規模營業人）：國稅局按營業額 1% 查定課徵。"
    "使用統一發票：售價含 5% 營業稅，店家實收為售價 ÷ 1.05；"
    "買食材、包材取得的發票稅額（進項稅額）可以扣抵，實際繳的稅會更少。"
    "本試算沒有扣抵進項稅額，所以結果偏保守（門檻略高）。"
)

STATUS_SURPLUS = "人手偏多"
STATUS_BALANCED = "人手剛好"
STATUS_TIGHT = "人手偏緊"

PLAN_NAMES = ("A", "B", "C")

# 作者門市範例：作者經營的早午餐加盟門市 2025/04–2026/03 的月平均數字
AUTHOR_EXAMPLE: dict = {
    "monthly_revenue": 409_606,
    "food_cost_rate": 0.3575,
    "other_variable_rate": 0.03,  # 包材 1.5% ＋ 外送抽成（外送佔 4.5% × 平台抽 33%）約 1.5%
    "tax_type": TAX_SMALL,
    "avg_ticket": 164.3,
    "open_days": 22.5,
    "ft_salaries": (45_000, 42_000),  # 老闆（領月薪）＋ 正職 1 人
    "pt_staff": ((200, 74), (200, 35)),  # 兼職（時薪, 每月時數）：每週 17、8 小時 × 52 ÷ 12
    "target_labor_rate": 0.30,
    "ft_multiplier": FT_MULTIPLIER,
    "pt_multiplier": PT_MULTIPLIER,
    "monthly_fixed_cost": 49_717,  # 房租 33,000 ＋ 水電 12,217 ＋ 其他 4,500
}

# 作者門市範例的三個增聘方案
EXAMPLE_PLANS: dict[str, dict] = {
    "A": {"ft_salaries": (32_000,), "pt_staff": ()},  # 純正職
    "B": {"ft_salaries": (), "pt_staff": ((200, 60), (200, 40))},  # 純兼職
    "C": {"ft_salaries": (32_000,), "pt_staff": ((200, 40),)},  # 正職＋兼職
}


# ---------------------------------------------------------------------------
# 輸入與輸出
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class StoreInput:
    monthly_revenue: float
    food_cost_rate: float
    other_variable_rate: float
    tax_type: str
    avg_ticket: float
    open_days: float
    ft_salaries: tuple[float, ...]  # 每位正職的月薪
    pt_staff: tuple[tuple[float, float], ...]  # 每位兼職的（時薪, 每月時數）
    target_labor_rate: float
    ft_multiplier: float = FT_MULTIPLIER
    pt_multiplier: float = PT_MULTIPLIER
    monthly_fixed_cost: Optional[float] = None  # 選填：只用來顯示預估淨利


@dataclass(frozen=True)
class HirePlan:
    """一個增聘方案：要多請的正職（月薪）與兼職（時薪, 每月時數），人數不限。"""
    ft_salaries: tuple[float, ...] = ()
    pt_staff: tuple[tuple[float, float], ...] = ()

    @property
    def is_empty(self) -> bool:
        return not self.ft_salaries and not self.pt_staff

    def describe(self) -> str:
        parts = []
        if self.ft_salaries:
            parts.append(f"正職 {len(self.ft_salaries)} 人")
        if self.pt_staff:
            parts.append(f"兼職 {len(self.pt_staff)} 人")
        return "＋".join(parts) or "未設定"


@dataclass(frozen=True)
class Baseline:
    """未增聘前的現況。"""
    labor_cost: float  # 每月真實人事成本（含勞健保等法定負擔）
    total_hours: float
    labor_rate: float  # 人事成本率（佔營業額）
    hourly_cost: float  # 每小時真實人事成本
    splh: float  # 現有每工時營業額
    target_splh: float  # 目標每工時營業額
    status: str  # 人手偏多／剛好／偏緊
    keep_rate: float  # 每多賣 1 元能留下的錢
    food_labor_rate: float  # 食材＋人事佔營業額
    net_profit: Optional[float]  # 有填固定成本才計算


@dataclass(frozen=True)
class HireOption:
    """一個增聘方案的結果。"""
    added_hours: float
    added_cost: float  # 每月新增真實人事成本
    hourly_cost: float  # 這個方案每小時真實成本
    extra_revenue: Optional[float]  # 每月要多做的營業額；賣越多虧越多時為 None
    growth_rate: Optional[float]  # 營業額要成長幾 %
    extra_customers_per_day: Optional[float]  # 每天要多幾位客人
    splh_if_flat: float  # 營業額沒成長時的 SPLH
    profit_if_flat: Optional[float]  # 營業額沒成長時的預估淨利（有填固定成本才計算）


# ---------------------------------------------------------------------------
# 計算
# ---------------------------------------------------------------------------
def _div(a: float, b: float) -> float:
    return a / b if b else 0.0


def tax_keep_ratio(tax_type: str) -> float:
    """營業額扣掉營業稅後，店家實際留下的比例。"""
    if tax_type == TAX_SMALL:
        return 0.99
    if tax_type == TAX_INVOICE:
        return 1 / 1.05
    raise ValueError(f"未知的營業稅類型：{tax_type}")


def keep_rate(s: StoreInput) -> float:
    """每多賣 1 元，扣掉營業稅、食材與其他變動成本後能留下的錢。"""
    return tax_keep_ratio(s.tax_type) - s.food_cost_rate - s.other_variable_rate


def staff_cost(ft_salaries, pt_staff, ft_multiplier: float, pt_multiplier: float) -> float:
    """逐人加總：正職月薪 × 正職倍數 ＋ 兼職時薪 × 每月時數 × 兼職倍數。"""
    ft = sum(ft_salaries) * ft_multiplier
    pt = sum(wage * hours for wage, hours in pt_staff) * pt_multiplier
    return ft + pt


def staff_hours(ft_salaries, pt_staff) -> float:
    """正職每人 176 小時 ＋ 每位兼職的每月時數。"""
    return len(ft_salaries) * FT_MONTHLY_HOURS + sum(hours for _, hours in pt_staff)


def labor_cost(s: StoreInput) -> float:
    return staff_cost(s.ft_salaries, s.pt_staff, s.ft_multiplier, s.pt_multiplier)


def total_hours(s: StoreInput) -> float:
    return staff_hours(s.ft_salaries, s.pt_staff)


def classify(splh: float, target_splh: float) -> str:
    """SPLH 和目標比：低 10% 以上人手偏多，高 10% 以上人手偏緊。"""
    if target_splh <= 0:
        return STATUS_BALANCED
    ratio = splh / target_splh
    if ratio < 1 - SPLH_BAND:
        return STATUS_SURPLUS
    if ratio > 1 + SPLH_BAND:
        return STATUS_TIGHT
    return STATUS_BALANCED


def evaluate_baseline(s: StoreInput) -> Baseline:
    cost = labor_cost(s)
    hours = total_hours(s)
    hourly = _div(cost, hours)
    splh = _div(s.monthly_revenue, hours)
    target = _div(hourly, s.target_labor_rate)
    k = keep_rate(s)
    labor_rate = _div(cost, s.monthly_revenue)
    profit = (None if s.monthly_fixed_cost is None
              else s.monthly_revenue * k - s.monthly_fixed_cost - cost)
    return Baseline(
        labor_cost=cost,
        total_hours=hours,
        labor_rate=labor_rate,
        hourly_cost=hourly,
        splh=splh,
        target_splh=target,
        status=classify(splh, target),
        keep_rate=k,
        food_labor_rate=s.food_cost_rate + labor_rate,
        net_profit=profit,
    )


def evaluate_hire(s: StoreInput, base: Baseline, added_cost: float, added_hours: float) -> HireOption:
    """新增 added_cost 元人事成本、added_hours 小時後，營業額要多做多少才不會少賺。"""
    if base.keep_rate > 0:
        extra = added_cost / base.keep_rate
        growth = _div(extra, s.monthly_revenue)
        per_day = (extra / s.open_days / s.avg_ticket
                   if s.open_days > 0 and s.avg_ticket > 0 else None)
    else:
        extra = growth = per_day = None
    hours = base.total_hours + added_hours
    return HireOption(
        added_hours=added_hours,
        added_cost=added_cost,
        hourly_cost=_div(added_cost, added_hours),
        extra_revenue=extra,
        growth_rate=growth,
        extra_customers_per_day=per_day,
        splh_if_flat=_div(s.monthly_revenue, hours),
        profit_if_flat=None if base.net_profit is None else base.net_profit - added_cost,
    )


def evaluate_plan(s: StoreInput, base: Baseline, plan: HirePlan) -> HireOption:
    """一個增聘方案（正職、兼職人數不限）的結果。"""
    cost = staff_cost(plan.ft_salaries, plan.pt_staff, s.ft_multiplier, s.pt_multiplier)
    return evaluate_hire(s, base, cost, staff_hours(plan.ft_salaries, plan.pt_staff))


def hours_short_of_target(s: StoreInput, base: Baseline) -> float:
    """要回到目標 SPLH，每月約還缺幾小時（人手偏緊時使用）。"""
    if base.target_splh <= 0:
        return 0.0
    return max(0.0, s.monthly_revenue / base.target_splh - base.total_hours)


def hours_over_target(s: StoreInput, base: Baseline) -> float:
    """要達到目標 SPLH，每月約可減少幾小時（人手偏多時使用）。"""
    if base.target_splh <= 0:
        return 0.0
    return max(0.0, base.total_hours - s.monthly_revenue / base.target_splh)


def example_input() -> StoreInput:
    """作者門市範例的輸入。"""
    return StoreInput(**AUTHOR_EXAMPLE)


def example_plans() -> dict[str, HirePlan]:
    """作者門市範例的 A／B／C 三個增聘方案。"""
    return {name: HirePlan(**plan) for name, plan in EXAMPLE_PLANS.items()}
