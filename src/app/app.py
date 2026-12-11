#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
多請一個人，划不划算？—— 餐飲門市增聘試算（Streamlit 網頁）

計算公式都在 calculator.py；這個檔案只負責畫面。
"""

from __future__ import annotations

from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

import calculator as calc

APP_DIR = Path(__file__).resolve().parent
DATA_DIR = APP_DIR.parents[1] / "data" / "processed"

# 圖表配色：沿用深黑極簡數據風（底色與文字色在 .streamlit/config.toml）
COLOR_PLAN = "#38BDF8"  # 亮青：重點數據
COLOR_MUTED = "#6B7280"  # 中灰：對照
COLOR_WARN = "#FBBF24"  # 黃：留意
COLOR_BAD = "#F87171"  # 紅：不利
COLOR_BAND = "#1F2937"  # 深灰藍：目標區間底色

PRIME_COST_WARN = 0.65  # 食材＋人事超過營業額 65% 時提醒（業界常用的經驗值）

st.set_page_config(page_title="多請一個人，划不划算？", layout="wide")
st.html(f"<style>{(APP_DIR / 'theme.css').read_text(encoding='utf-8')}</style>")


# ---------------------------------------------------------------------------
# 參考資料（本專案 data/processed 內的 CSV）
# ---------------------------------------------------------------------------
@st.cache_data(show_spinner=False)
def load_reference() -> dict:
    wage = pd.read_csv(DATA_DIR / "clean_minimum_wage_index_2015_2026.csv", encoding="utf-8-sig")
    latest = wage.sort_values("effective_year").iloc[-1]
    cost = pd.read_csv(DATA_DIR / "clean_cost_structure_2015_2024.csv", encoding="utf-8-sig")
    rest = cost[(cost["industry_category"] == "餐館業") & (cost["survey_year"] >= 2018)]
    return {
        "wage_year": int(latest["effective_year"]),
        "min_monthly": int(latest["monthly_wage"]),
        "min_hourly": int(latest["hourly_wage"]),
        "industry_labor": float(rest["labor_cost_pct"].mean()) / 100,
        "industry_years": f"{int(rest['survey_year'].min())}–{int(rest['survey_year'].max())}",
    }


try:
    REF = load_reference()
except (OSError, KeyError, IndexError, ValueError) as err:
    st.error(f"讀不到 data/processed 內的參考資料，請先執行 `python src/etl/build_database.py`。（{err}）")
    st.stop()


# ---------------------------------------------------------------------------
# 案例選單與欄位預設值
# ---------------------------------------------------------------------------
CASE_EXAMPLE = "作者門市範例"
CASE_CUSTOM = "自行輸入數據"
PCT_KEYS = {"food_cost_rate", "other_variable_rate", "target_labor_rate"}
SCALAR_KEYS = ["monthly_revenue", "food_cost_rate", "other_variable_rate", "tax_type", "avg_ticket",
               "open_days", "target_labor_rate", "monthly_fixed_cost"]

# 人員名單：(群組代號, 正職或兼職, 人數上限)。正職每人填月薪；兼職每人填時薪與每月時數
GROUPS = {
    "cur_ft": ("ft", 20),  # 現有正職
    "cur_pt": ("pt", 20),  # 現有兼職
    "a_ft": ("ft", 10),  # 方案 A 增聘正職
    "b_pt": ("pt", 10),  # 方案 B 增聘兼職
    "c_ft": ("ft", 10),  # 方案 C 增聘正職
    "c_pt": ("pt", 10),  # 方案 C 增聘兼職
}


def example_people() -> dict[str, tuple]:
    plans = calc.EXAMPLE_PLANS
    return {
        "cur_ft": calc.AUTHOR_EXAMPLE["ft_salaries"],
        "cur_pt": calc.AUTHOR_EXAMPLE["pt_staff"],
        "a_ft": plans["A"]["ft_salaries"],
        "b_pt": plans["B"]["pt_staff"],
        "c_ft": plans["C"]["ft_salaries"],
        "c_pt": plans["C"]["pt_staff"],
    }


def case_values(case: str) -> dict:
    """畫面欄位的值：自行輸入時全部空白；百分比欄位以 % 顯示（35.75 代表 35.75%）。"""
    ex = calc.AUTHOR_EXAMPLE
    custom = case == CASE_CUSTOM
    values: dict = {}
    for k in SCALAR_KEYS:
        v = ex[k]
        if isinstance(v, str):
            values[k] = v
        elif custom:
            values[k] = None
        else:
            values[k] = round(v * 100, 2) if k in PCT_KEYS else float(v)
    people = example_people()
    for g, (kind, limit) in GROUPS.items():
        rows = () if custom else people[g]
        values[f"{g}_count"] = None if custom else len(rows)
        for i in range(limit):
            row = rows[i] if i < len(rows) else None
            if kind == "ft":
                values[f"{g}_salary_{i}"] = None if row is None else float(row)
            else:
                values[f"{g}_wage_{i}"] = None if row is None else float(row[0])
                values[f"{g}_hours_{i}"] = None if row is None else float(row[1])
    # 法定負擔倍數兩種案例都用預設值
    values["ft_multiplier"] = calc.FT_MULTIPLIER
    values["pt_multiplier"] = calc.PT_MULTIPLIER
    return values


def apply_case() -> None:
    """依案例選單重設欄位；選範例時展開所有輸入區塊，自行輸入時全部收合。"""
    st.session_state.update(case_values(st.session_state.case))
    # 瀏覽器會記住區塊的展開狀態；每次切換案例換一組新的 key，區塊才會依案例重新展開或收合
    st.session_state.case_round = st.session_state.get("case_round", 0) + 1


def section(label: str, name: str):
    """側欄輸入區塊：作者門市範例時展開，自行輸入數據時收合。"""
    return st.expander(label, expanded=st.session_state.case == CASE_EXAMPLE,
                       key=f"{name}_{st.session_state.case_round}")


if "case" not in st.session_state:  # 第一次開啟：預設「自行輸入數據」，欄位空白、區塊收合
    st.session_state.case = CASE_CUSTOM
    apply_case()


# ---------------------------------------------------------------------------
# 格式
# ---------------------------------------------------------------------------
def yuan(x: float | None) -> str:
    return "—" if x is None else f"{x:,.0f} 元"


def pct(x: float | None, digits: int = 1) -> str:
    return "—" if x is None else f"{x * 100:.{digits}f}%"


def people(x: float | None) -> str:
    return "—" if x is None else f"約 {x:.1f} 位"


# ---------------------------------------------------------------------------
# 側欄：輸入
# ---------------------------------------------------------------------------
def num(label: str, key: str, lo: float, hi: float, step: float, fmt: str,
        placeholder: str, where=st, **kw) -> None:
    """數字欄位：value=None 讓「自行輸入數據」時是真正的空白，並顯示提示文字。"""
    where.number_input(label, lo, hi, value=None, step=step, format=fmt, key=key,
                       placeholder=placeholder, **kw)


def staff_inputs(group: str, count_label: str, count_hint: str, prefix: str = "") -> None:
    """先填人數，再依人數產生每個人的欄位（正職：月薪；兼職：時薪＋每月時數）。"""
    kind, limit = GROUPS[group]
    st.number_input(count_label, 0, limit, value=None, step=1, key=f"{group}_count",
                    placeholder=count_hint)
    count = st.session_state.get(f"{group}_count") or 0
    for i in range(int(count)):
        if kind == "ft":
            num(f"{prefix}正職 {i + 1} 月薪（元）", f"{group}_salary_{i}", 0.0, 500_000.0, 500.0, "%.0f",
                f"至少 {REF['min_monthly']:,}")
        else:
            c1, c2 = st.columns(2)
            num(f"{prefix}兼職 {i + 1} 時薪（元）", f"{group}_wage_{i}", 0.0, 5_000.0, 5.0, "%.0f",
                f"至少 {REF['min_hourly']}", where=c1)
            num(f"{prefix}兼職 {i + 1} 每月時數（小時）", f"{group}_hours_{i}", 0.0, 744.0, 1.0, "%.0f",
                "例如 60", where=c2, help="這位兼職一個月上幾小時。每週時數 × 4.33 ≈ 每月時數。")


with st.sidebar:
    st.selectbox("案例", [CASE_CUSTOM, CASE_EXAMPLE], key="case", on_change=apply_case,
                 help="「自行輸入數據」從空白開始；「作者門市範例」載入作者經營的早午餐加盟門市"
                      "月平均數字，並展開所有區塊。載入後仍可修改任何欄位。")

    with section("1. 營收與成本", "exp_revenue"):
        num("每月營業額（元）", "monthly_revenue", 0.0, 50_000_000.0, 10_000.0, "%.0f", "例如 400000",
            help="含稅的月營業額，可用近幾個月的平均。")
        num("食材成本率（%）", "food_cost_rate", 0.0, 100.0, 0.25, "%.2f", "例如 35",
            help="食材成本佔營業額的比例。")
        num("其他變動成本率（%）", "other_variable_rate", 0.0, 100.0, 0.25, "%.2f", "例如 3",
            help="會跟著營業額一起增減的費用：包材、外送平台抽成、刷卡手續費等。"
                 "作者門市：包材 1.5% ＋ 外送抽成約 1.5%。")
        st.radio("營業稅", calc.TAX_OPTIONS, key="tax_type", help=calc.TAX_NOTE)
        c1, c2 = st.columns(2)
        num("平均客單價（元）", "avg_ticket", 0.0, 10_000.0, 5.0, "%.1f", "例如 160", where=c1)
        num("每月營業天數", "open_days", 0.0, 31.0, 0.5, "%.1f", "例如 26", where=c2)
        num("選填：每月固定成本總額（元）", "monthly_fixed_cost", 0.0, 50_000_000.0, 1_000.0, "%.0f",
            "不填也能試算",
            help="房租、水電、折舊、加盟月費等不隨營業額變動的費用。只用來顯示預估淨利，"
                 "不影響增聘門檻；空白或 0 代表不顯示淨利。"
                 "作者門市：房租 33,000 ＋ 水電 12,217 ＋ 其他 4,500。")

    with section("2. 現有人力", "exp_staff"):
        staff_inputs("cur_ft", "正職人數", "例如 2")
        st.caption(f"老闆若在店內領月薪，也算一位正職。每位正職每月以 {calc.FT_MONTHLY_HOURS} 小時計；"
                   "填薪資條上的月薪，勞健保等雇主負擔會自動加上。")
        staff_inputs("cur_pt", "兼職人數", "例如 2，沒有請填 0")
        num("目標人事成本率（%）", "target_labor_rate", 1.0, 100.0, 0.5, "%.1f", "例如 30",
            help=f"希望人事成本佔營業額多少。參考：經濟部調查餐館業 {REF['industry_years']} "
                 f"平均約 {REF['industry_labor'] * 100:.1f}%。")

    with section("3. 增聘方案", "exp_hire"):
        st.caption(f"三個方案可以各自設定，不需要的方案人數填 0。新正職每人每月以 "
                   f"{calc.FT_MONTHLY_HOURS} 小時計；新兼職依各自的每月時數。")
        st.markdown("**方案 A：只增聘正職**")
        staff_inputs("a_ft", "增聘正職人數", "例如 1")
        st.markdown("**方案 B：只增聘兼職**")
        staff_inputs("b_pt", "增聘兼職人數", "例如 2")
        st.markdown("**方案 C：正職＋兼職**")
        staff_inputs("c_ft", "增聘正職人數", "例如 1")
        staff_inputs("c_pt", "增聘兼職人數", "例如 1")

    with section("進階設定：勞健保等雇主負擔倍數", "exp_advanced"):
        c1, c2 = st.columns(2)
        c1.number_input("正職倍數", 1.0, 2.0, step=0.01, format="%.2f", key="ft_multiplier")
        c2.number_input("兼職倍數", 1.0, 2.0, step=0.01, format="%.2f", key="pt_multiplier")
        st.caption("已預填 1.20，一般不用改。月薪 × 倍數 ＝ 店家實際付出的人事成本"
                   "（含勞保、就保、健保、勞退 6%、職保）。正職 2026 年約 1.20；"
                   "兼職依投保方式約 1.16–1.26。不含年終、特休與加班費。")


# ---------------------------------------------------------------------------
# 讀取側欄的值
# ---------------------------------------------------------------------------
ss = st.session_state


def read_group(group: str) -> tuple | None:
    """依人數讀出名單；人數或任何一個人的欄位還沒填時回傳 None。"""
    kind, _ = GROUPS[group]
    count = ss.get(f"{group}_count")
    if count is None:
        return None
    rows = []
    for i in range(int(count)):
        if kind == "ft":
            salary = ss.get(f"{group}_salary_{i}")
            if salary is None:
                return None
            rows.append(salary)
        else:
            wage, hours = ss.get(f"{group}_wage_{i}"), ss.get(f"{group}_hours_{i}")
            if wage is None or hours is None:
                return None
            rows.append((wage, hours))
    return tuple(rows)


groups = {g: read_group(g) for g in GROUPS}
plans = {
    "A": None if groups["a_ft"] is None else calc.HirePlan(ft_salaries=groups["a_ft"]),
    "B": None if groups["b_pt"] is None else calc.HirePlan(pt_staff=groups["b_pt"]),
    "C": (None if groups["c_ft"] is None or groups["c_pt"] is None
          else calc.HirePlan(groups["c_ft"], groups["c_pt"])),
}
revenue_ready = all(ss.get(k) is not None for k in
                    ["monthly_revenue", "food_cost_rate", "other_variable_rate", "avg_ticket", "open_days"])
staff_ready = (groups["cur_ft"] is not None and groups["cur_pt"] is not None
               and ss.get("target_labor_rate") is not None)
hire_ready = all(p is not None for p in plans.values()) and any(not p.is_empty for p in plans.values())
unfinished = [name for name, ok in [("1. 營收與成本", revenue_ready), ("2. 現有人力", staff_ready),
                                    ("3. 增聘方案", hire_ready)] if not ok]


# ---------------------------------------------------------------------------
# 主畫面
# ---------------------------------------------------------------------------
st.title("多請一個人，划不划算？")
st.caption("輸入門市的營業額、成本與人力，算出「增聘後營業額至少要多做多少、每天要多幾位客人，才不會少賺」。")


def show_guide() -> None:
    """還沒填完必要欄位時的操作引導。"""
    with st.container(border=True):
        st.markdown("#### 怎麼使用")
        st.markdown("**左側輸入端**：展開 3 個區塊，填入店裡的數字（每月平均即可）。")
        c1, c2, c3 = st.columns(3)
        c1.markdown("**1. 營收與成本**\n\n每月營業額、食材成本率、其他變動成本率（包材、外送抽成）、"
                    "營業稅、平均客單價、每月營業天數")
        c2.markdown("**2. 現有人力**\n\n先填正職、兼職人數，再逐人填正職月薪、兼職時薪與每月時數，"
                    "以及希望的人事成本率")
        c3.markdown("**3. 增聘方案**\n\n最多三個方案：A 只增聘正職、B 只增聘兼職、C 正職＋兼職，"
                    "人數、薪資與時數都可以自由設定")
        st.markdown("**右側結果**：填完後會自動算出")
        st.markdown(
            "- **現有與目標每工時營業額（SPLH）**：平均每上 1 小時班做出多少營業額，"
            "和目標比，判斷人手偏多、剛好還是偏緊。\n"
            "- **多請一個人，每天要多接幾位客人**：每個方案新增幾小時、每小時真實成本、"
            "營收要多做多少、每天多幾位客人才不會少賺，並給出建議。"
        )
    st.info("手邊暫時沒有數字，或想先看看試算效果？從左上角「案例」選單切換到「作者門市範例」。")
    if unfinished:
        st.caption("還沒填完的區塊：" + "、".join(unfinished))


if unfinished or ss.get("ft_multiplier") is None or ss.get("pt_multiplier") is None:
    show_guide()
    st.stop()

store = calc.StoreInput(
    monthly_revenue=ss.monthly_revenue,
    food_cost_rate=ss.food_cost_rate / 100,
    other_variable_rate=ss.other_variable_rate / 100,
    tax_type=ss.tax_type,
    avg_ticket=ss.avg_ticket,
    open_days=ss.open_days,
    ft_salaries=groups["cur_ft"],
    pt_staff=groups["cur_pt"],
    target_labor_rate=ss.target_labor_rate / 100,
    ft_multiplier=ss.ft_multiplier,
    pt_multiplier=ss.pt_multiplier,
    monthly_fixed_cost=ss.monthly_fixed_cost or None,  # 0 或空白代表沒填
)
if store.monthly_revenue <= 0 or calc.total_hours(store) <= 0:
    st.info("請填入大於 0 的每月營業額，以及至少一位正職或有時數的兼職。")
    st.stop()

base = calc.evaluate_baseline(store)
active = {name: p for name, p in plans.items() if not p.is_empty}
results = {name: calc.evaluate_plan(store, base, p) for name, p in active.items()}
labels = {name: f"方案 {name}（{p.describe()}）" for name, p in active.items()}

# 基本工資提醒（老闆依法不是勞工，現有正職可能含老闆，所以只檢查兼職與新進人員；只提醒不阻擋）
low = []
for g, who in [("cur_pt", "現有兼職"), ("a_ft", "方案 A 正職"), ("b_pt", "方案 B 兼職"),
               ("c_ft", "方案 C 正職"), ("c_pt", "方案 C 兼職")]:
    for i, row in enumerate(groups[g]):
        if GROUPS[g][0] == "ft" and 0 < row < REF["min_monthly"]:
            low.append(f"{who} {i + 1}")
        if GROUPS[g][0] == "pt" and 0 < row[0] < REF["min_hourly"]:
            low.append(f"{who} {i + 1}")
if low:
    st.warning(f"{'、'.join(low)} 的薪資低於 {REF['wage_year']} 年基本工資"
               f"（月薪 {REF['min_monthly']:,} 元、時薪 {REF['min_hourly']} 元）。")

# --- 一、現況 ---------------------------------------------------------------
st.subheader("一、現在的人力配置")
m1, m2, m3, m4 = st.columns(4)
m1.metric("每工時營業額（SPLH）", f"{base.splh:,.0f} 元",
          help="每月營業額 ÷ 每月總工時：平均每上 1 小時班，做出多少營業額。")
m2.metric("目標每工時營業額", f"{base.target_splh:,.0f} 元",
          help="每小時真實人事成本 ÷ 目標人事成本率。現有 SPLH 達到這個數字，人事成本率就剛好等於目標。")
m3.metric("人事成本率", pct(base.labor_rate),
          help=f"每月真實人事成本 {yuan(base.labor_cost)} ÷ 營業額（含勞健保等雇主負擔）。")
m4.metric("預估每月淨利", yuan(base.net_profit),
          help="營業額 × 每賣 1 元能留下的錢 − 固定成本 − 人事成本。沒填固定成本時不顯示。")

st.caption(f"正職 {len(store.ft_salaries)} 人、兼職 {len(store.pt_staff)} 人，每月共 "
           f"{base.total_hours:,.0f} 小時｜每小時真實人事成本 {base.hourly_cost:,.0f} 元｜"
           f"每多賣 1 元能留下 {base.keep_rate:.2f} 元（扣掉營業稅、食材與其他變動成本）")

status_text = {
    calc.STATUS_SURPLUS: "每小時做出的營業額低於目標 10% 以上：**人手偏多**，人事成本率會高於目標。",
    calc.STATUS_BALANCED: "每小時做出的營業額在目標 ±10% 內：**人手剛好**。",
    calc.STATUS_TIGHT: "每小時做出的營業額高於目標 10% 以上：**人手偏緊**，現場可能忙不過來。",
}[base.status]
st.markdown(f"判斷：{status_text}")

# --- 二、方案比較 -------------------------------------------------------------
st.subheader("二、增聘方案比較")

if base.keep_rate <= 0:
    st.error("目前每多賣 1 元，扣掉營業稅、食材與其他變動成本後已經沒有剩：賣越多虧越多，"
             "不論營業額做到多少都補不回新增的人事成本。請先檢查菜單定價與食材成本。")

ROWS = [
    ("增聘內容", lambda p, r: p.describe()),
    ("新增每月時數", lambda p, r: f"{r.added_hours:,.0f} 小時"),
    ("每月新增人事成本（含勞健保）", lambda p, r: yuan(r.added_cost)),
    ("每小時真實成本", lambda p, r: yuan(r.hourly_cost)),
    ("每月需增加營收", lambda p, r: yuan(r.extra_revenue)),
    ("營收需成長", lambda p, r: pct(r.growth_rate)),
    ("每天需多接幾位客人", lambda p, r: people(r.extra_customers_per_day)),
    ("營業額沒成長時的每工時營業額", lambda p, r: f"{r.splh_if_flat:,.0f} 元"),
    ("營業額沒成長時的每月淨利", lambda p, r: yuan(r.profit_if_flat)),
]
table = pd.DataFrame({"項目": [name for name, _ in ROWS]})
for name, r in results.items():
    table[labels[name]] = [fmt(active[name], r) for _, fmt in ROWS]
st.dataframe(table, width="stretch", hide_index=True)
skipped = [f"方案 {n}" for n, p in plans.items() if p.is_empty]
st.caption((f"{'、'.join(skipped)} 人數為 0，未列入比較。" if skipped else "")
           + f"「每天需多接幾位客人」＝ 每月需增加營收 ÷ 每月營業天數 {store.open_days:g} 天 ÷ "
           f"平均客單價 {store.avg_ticket:,.1f} 元。各方案新增時數不同，請同時看「每小時真實成本」"
           "（單位成本）與「每天需多接幾位客人」（營收門檻）。")

# --- 圖表 ---------------------------------------------------------------------
label_color = "#F9FAFB" if st.context.theme.type == "dark" else "#31333F"
PLAN_COLORS = {"A": COLOR_PLAN, "B": COLOR_MUTED, "C": COLOR_WARN}


def bar_chart(df: pd.DataFrame, value: str, title: str, axis_title: str, fmt: str,
              rule: float | None = None, rule_note: str = "") -> alt.LayerChart:
    scale = alt.Scale(domain=[0, max(df[value].max(), rule or 0) * 1.2], nice=False)
    bars = alt.Chart(df).mark_bar().encode(
        x=alt.X(f"{value}:Q", title=axis_title, scale=scale),
        y=alt.Y("方案:N", sort=None, title=None, axis=alt.Axis(labelLimit=0),
                scale=alt.Scale(paddingInner=0.35, paddingOuter=0.2)),
        color=alt.Color("顏色:N", scale=None),
        tooltip=["方案", alt.Tooltip(f"{value}:Q", format=fmt)],
    )
    text = bars.mark_text(align="left", dx=4, color=label_color).encode(text="標籤:N")
    layers = bars + text
    if rule is not None:
        line = alt.Chart(pd.DataFrame({"x": [rule], "說明": [rule_note]})).mark_rule(
            color=COLOR_BAD, strokeDash=[6, 4], strokeWidth=2).encode(
            x=alt.X("x:Q", scale=scale), tooltip=["說明"])
        layers = layers + line
    return layers.properties(title=title, height=70 * len(df) + 40)


chart_rows = [(f"方案 {n}", r, PLAN_COLORS[n]) for n, r in results.items()]
g1, g2 = st.columns(2)
if all(r.extra_customers_per_day is not None for _, r, _ in chart_rows):
    df_c = pd.DataFrame([(n, r.extra_customers_per_day, c) for n, r, c in chart_rows],
                        columns=["方案", "每天多接客人", "顏色"])
    df_c["標籤"] = df_c["每天多接客人"].map(lambda v: f"{v:.1f} 位")
    g1.altair_chart(bar_chart(df_c, "每天多接客人", "每天需多接幾位客人（營收門檻）",
                              "位／天", ".1f"), width="stretch")
else:
    g1.info("每多賣 1 元沒有剩，或沒填客單價／營業天數，無法換算每天要多幾位客人。")
df_h = pd.DataFrame([(n, r.hourly_cost, c) for n, r, c in chart_rows],
                    columns=["方案", "每小時真實成本", "顏色"])
df_h["標籤"] = df_h["每小時真實成本"].map(lambda v: f"{v:,.0f} 元")
g2.altair_chart(bar_chart(df_h, "每小時真實成本", "每小時真實成本（單位成本）", "元／小時", ",.0f",
                          rule=base.hourly_cost,
                          rule_note=f"現有人力平均 {base.hourly_cost:,.0f} 元"), width="stretch")
g2.caption(f"紅色虛線是現有人力的平均每小時真實成本 {base.hourly_cost:,.0f} 元，"
           "方案低於這條線代表新增的人力比現有人力便宜。")

# --- 三、建議 -------------------------------------------------------------------
st.subheader("三、建議")

if base.keep_rate <= 0:
    st.error("**先不要增聘。** 每多賣 1 元都在虧，增聘只會虧更多。先調整定價或降低食材、包材等成本，"
             "讓每賣 1 元至少留下 0.15 元以上，再回來評估。")
elif base.status == calc.STATUS_SURPLUS:
    cut = calc.hours_over_target(store, base)
    st.error(
        f"**不建議增聘。** 現在每工時營業額 {base.splh:,.0f} 元，低於目標 {base.target_splh:,.0f} 元。\n\n"
        f"- 想維持現有人力：營業額要做到 {yuan(base.target_splh * base.total_hours)}。\n"
        f"- 或調整排班：每月約減少 {cut:,.0f} 小時（優先從客人少的時段減），人事成本率就會回到目標。"
    )
else:
    cheapest = min(results, key=lambda n: results[n].hourly_cost)
    lowest = min(results, key=lambda n: results[n].added_cost)
    lines = [
        f"- **每小時最便宜**：方案 {cheapest}，每小時 {yuan(results[cheapest].hourly_cost)}。",
        f"- **營收門檻最低**：方案 {lowest}，營收要成長 {pct(results[lowest].growth_rate)}，"
        + (f"每天約多接 {results[lowest].extra_customers_per_day:.1f} 位客人；"
           if results[lowest].extra_customers_per_day is not None else "")
        + f"但它只多 {results[lowest].added_hours:,.0f} 小時，要確認這些時數夠用。",
        "- 兼職可以只排在尖峰時段，調度比較有彈性；正職比較穩定，訓練成本較低。",
    ]
    if base.status == calc.STATUS_TIGHT:
        short = calc.hours_short_of_target(store, base)
        st.warning(f"**可以考慮增聘。** 現在每工時營業額 {base.splh:,.0f} 元，"
                   f"比目標 {base.target_splh:,.0f} 元高出 10% 以上，現場可能已經忙不過來，"
                   "持續下去容易出餐變慢、員工離職。\n\n"
                   f"- 要回到目標，每月約還缺 **{short:,.0f} 小時**，優先挑新增時數接近這個數字的方案。\n"
                   + "\n".join(lines))
    else:
        st.success(f"**現在人手剛好，增聘前先想清楚營業額能不能跟上。** 現在每工時營業額 "
                   f"{base.splh:,.0f} 元，在目標 {base.target_splh:,.0f} 元的 ±10% 內。\n\n"
                   + "\n".join(lines)
                   + "\n- 如果沒把握每天多接這麼多客人，先不要增聘，可以先調整現有人員的排班。")

if base.food_labor_rate > PRIME_COST_WARN:
    st.warning(f"食材＋人事已佔營業額 {pct(base.food_labor_rate)}，超過業界常用的 65% 提醒線，"
               "增聘前請特別留意成本。")

# --- 說明 -------------------------------------------------------------------------
with st.expander("計算方式、資料來源與限制"):
    st.markdown(f"""
**計算方式**
- 人事成本逐人加總：每位正職月薪 × 正職倍數 ＋ 每位兼職時薪 × 每月時數 × 兼職倍數
- 每月總工時 ＝ 正職人數 × {calc.FT_MONTHLY_HOURS} 小時 ＋ 每位兼職的每月時數
- 每工時營業額（SPLH）＝ 每月營業額 ÷ 每月總工時
- 每小時真實人事成本 ＝ 每月真實人事成本 ÷ 每月總工時
- 目標每工時營業額 ＝ 每小時真實人事成本 ÷ 目標人事成本率
- 每多賣 1 元能留下的錢 ＝ 扣掉營業稅後的比例 − 食材成本率 − 其他變動成本率
- 每月需增加營收 ＝ 方案新增人事成本 ÷ 每多賣 1 元能留下的錢
- 每天需多接幾位客人 ＝ 每月需增加營收 ÷ 每月營業天數 ÷ 平均客單價

房租、水電等固定費用不管增不增聘都一樣，所以**不影響增聘門檻**，只影響預估淨利。

**營業稅**：{calc.TAX_NOTE}

**參考資料**
- 基本工資：勞動部公告，{REF['wage_year']} 年月薪 {REF['min_monthly']:,} 元、時薪 {REF['min_hourly']} 元
- 餐館業人事成本率：經濟部「餐飲業經營實況調查」{REF['industry_years']} 平均約 {REF['industry_labor'] * 100:.1f}%
- 作者門市範例：作者經營的早午餐加盟門市 2025/04–2026/03 月平均數字，只作示範

**限制**
- 每工時營業額是整個月的平均，看不出尖峰時段是否忙不過來。
- 人事成本只含勞健保等法定負擔，不含年終、特休、加班費與招募訓練成本。
- 沒有計算「不增聘」的代價，例如加班費、員工離職或尖峰時段流失的客人。
- 結果只供參考，不構成財務建議。
""")
