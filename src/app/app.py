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
INPUT_KEYS = [k for k in calc.AUTHOR_EXAMPLE if k not in ("ft_multiplier", "pt_multiplier")]


def case_values(case: str) -> dict:
    """畫面欄位的值：百分比欄位以 % 顯示（35.75 代表 35.75%）。"""
    values = {}
    for k, v in calc.AUTHOR_EXAMPLE.items():
        if isinstance(v, str):
            values[k] = v
        elif case == CASE_CUSTOM:
            values[k] = None
        else:
            values[k] = round(v * 100, 2) if k in PCT_KEYS else float(v)
    # 法定負擔倍數兩種案例都用預設值
    values["ft_multiplier"] = calc.FT_MULTIPLIER
    values["pt_multiplier"] = calc.PT_MULTIPLIER
    return values


def apply_case() -> None:
    st.session_state.update(case_values(st.session_state.case))


if "case" not in st.session_state:
    st.session_state.case = CASE_EXAMPLE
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
with st.sidebar:
    st.selectbox("案例", [CASE_EXAMPLE, CASE_CUSTOM], key="case", on_change=apply_case,
                 help="「作者門市範例」載入作者經營的早午餐加盟門市月平均數字；"
                      "「自行輸入數據」會清空欄位。載入後仍可修改任何欄位。")

    st.header("1. 營收與成本")
    st.number_input("每月營業額（元）", 0.0, 50_000_000.0, step=10_000.0, format="%.0f",
                    key="monthly_revenue", help="含稅的月營業額，可用近幾個月的平均。")
    st.number_input("食材成本率（%）", 0.0, 100.0, step=0.25, format="%.2f", key="food_cost_rate",
                    help="食材成本佔營業額的比例。")
    st.number_input("其他變動成本率（%）", 0.0, 100.0, step=0.25, format="%.2f",
                    key="other_variable_rate",
                    help="會跟著營業額一起增減的費用：包材、外送平台抽成、刷卡手續費等。"
                         "作者門市：包材 1.5% ＋ 外送抽成約 1.5%。")
    st.radio("營業稅", calc.TAX_OPTIONS, key="tax_type", help=calc.TAX_NOTE)
    c1, c2 = st.columns(2)
    c1.number_input("平均客單價（元）", 0.0, 10_000.0, step=5.0, format="%.1f", key="avg_ticket")
    c2.number_input("每月營業天數", 0.0, 31.0, step=0.5, format="%.1f", key="open_days")

    st.header("2. 現有人力")
    c1, c2 = st.columns(2)
    c1.number_input("正職人數", 0.0, 100.0, step=1.0, format="%.0f", key="ft_count",
                    help=f"老闆若在店內領月薪，也算一位。每位正職每月以 {calc.FT_MONTHLY_HOURS} 小時計。")
    c2.number_input("正職平均月薪（元）", 0.0, 500_000.0, step=500.0, format="%.0f",
                    key="ft_avg_salary", help="填薪資條上的月薪，勞健保等雇主負擔會自動加上。")
    c1, c2 = st.columns(2)
    c1.number_input("兼職平均時薪（元）", 0.0, 5_000.0, step=5.0, format="%.0f", key="pt_hourly_wage")
    c2.number_input("兼職每月總工時", 0.0, 5_000.0, step=1.0, format="%.0f", key="pt_monthly_hours",
                    help="所有兼職加起來一個月上幾小時。每週工時 × 4.33 ≈ 每月工時。")
    st.number_input("目標人事成本率（%）", 1.0, 100.0, step=0.5, format="%.1f", key="target_labor_rate",
                    help=f"希望人事成本佔營業額多少。參考：經濟部調查餐館業 {REF['industry_years']} "
                         f"平均約 {REF['industry_labor'] * 100:.1f}%。")

    st.header("3. 增聘方案")
    st.number_input("方案 A：新正職月薪（元）", 0.0, 500_000.0, step=500.0, format="%.0f",
                    key="new_ft_salary")
    st.number_input("方案 B：新兼職時薪（元）", 0.0, 5_000.0, step=5.0, format="%.0f", key="new_pt_wage")
    st.caption(f"兩個方案都以每月多 {calc.FT_MONTHLY_HOURS} 小時比較（一位正職的工時），"
               "方案 B 可以由幾位兼職分攤。")

    with st.expander("進階：勞健保等雇主負擔倍數"):
        c1, c2 = st.columns(2)
        c1.number_input("正職倍數", 1.0, 2.0, step=0.01, format="%.2f", key="ft_multiplier")
        c2.number_input("兼職倍數", 1.0, 2.0, step=0.01, format="%.2f", key="pt_multiplier")
        st.caption("月薪 × 倍數 ＝ 店家實際付出的人事成本（含勞保、就保、健保、勞退 6%、職保）。"
                   "正職 2026 年約 1.20；兼職依投保方式約 1.16–1.26。不含年終、特休與加班費。")

    st.number_input("選填：每月固定成本總額（元）", 0.0, 50_000_000.0, step=1_000.0, format="%.0f",
                    key="monthly_fixed_cost",
                    help="房租、水電、折舊、加盟月費等不隨營業額變動的費用。只用來顯示預估淨利，"
                         "不影響增聘門檻；填 0 代表不顯示淨利。作者門市：房租 33,000 ＋ 水電 12,217 ＋ 其他 4,500。")


# ---------------------------------------------------------------------------
# 主畫面
# ---------------------------------------------------------------------------
st.title("多請一個人，划不划算？")
st.caption("輸入門市的營業額、成本與人力，算出「增聘後營業額至少要多做多少、每天要多幾位客人，才不會少賺」。")

ss = st.session_state
missing = [k for k in INPUT_KEYS if k != "monthly_fixed_cost" and ss.get(k) is None]
if missing:
    st.info("請在左側填完所有欄位（「每月固定成本總額」可以不填或填 0）。")
    st.stop()

store = calc.StoreInput(
    monthly_revenue=ss.monthly_revenue,
    food_cost_rate=ss.food_cost_rate / 100,
    other_variable_rate=ss.other_variable_rate / 100,
    tax_type=ss.tax_type,
    avg_ticket=ss.avg_ticket,
    open_days=ss.open_days,
    ft_count=ss.ft_count,
    ft_avg_salary=ss.ft_avg_salary,
    pt_hourly_wage=ss.pt_hourly_wage,
    pt_monthly_hours=ss.pt_monthly_hours,
    target_labor_rate=ss.target_labor_rate / 100,
    ft_multiplier=ss.ft_multiplier,
    pt_multiplier=ss.pt_multiplier,
    monthly_fixed_cost=ss.monthly_fixed_cost or None,  # 0 或空白代表沒填
)
if store.monthly_revenue <= 0 or calc.total_hours(store) <= 0:
    st.info("請填入大於 0 的每月營業額，以及至少一位正職或兼職工時。")
    st.stop()

base = calc.evaluate_baseline(store)
opt_a = calc.hire_fulltime(store, base, ss.new_ft_salary)
opt_b = calc.hire_parttime(store, base, ss.new_pt_wage)

# 基本工資提醒（老闆依法不是勞工，正職平均含老闆時可能低於下限，所以只提醒不阻擋）
wage_notes = []
if 0 < ss.new_ft_salary < REF["min_monthly"]:
    wage_notes.append(f"方案 A 月薪低於 {REF['wage_year']} 年基本工資 {REF['min_monthly']:,} 元")
if 0 < ss.new_pt_wage < REF["min_hourly"]:
    wage_notes.append(f"方案 B 時薪低於 {REF['wage_year']} 年基本工資 {REF['min_hourly']} 元")
if 0 < ss.pt_hourly_wage < REF["min_hourly"]:
    wage_notes.append(f"現有兼職時薪低於 {REF['wage_year']} 年基本工資 {REF['min_hourly']} 元")
if wage_notes:
    st.warning("；".join(wage_notes) + "。")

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

st.caption(f"每月總工時 {base.total_hours:,.0f} 小時｜每小時真實人事成本 {base.hourly_cost:,.0f} 元｜"
           f"每多賣 1 元能留下 {base.keep_rate:.2f} 元（扣掉營業稅、食材與其他變動成本）")

status_text = {
    calc.STATUS_SURPLUS: "每小時做出的營業額低於目標 10% 以上：**人手偏多**，人事成本率會高於目標。",
    calc.STATUS_BALANCED: "每小時做出的營業額在目標 ±10% 內：**人手剛好**。",
    calc.STATUS_TIGHT: "每小時做出的營業額高於目標 10% 以上：**人手偏緊**，現場可能忙不過來。",
}[base.status]
st.markdown(f"判斷：{status_text}")

# --- 二、方案比較 -------------------------------------------------------------
st.subheader(f"二、增聘方案比較（同樣每月多 {calc.FT_MONTHLY_HOURS} 小時）")

if base.keep_rate <= 0:
    st.error("目前每多賣 1 元，扣掉營業稅、食材與其他變動成本後已經沒有剩：賣越多虧越多，"
             "不論營業額做到多少都補不回新增的人事成本。請先檢查菜單定價與食材成本。")

name_a, name_b = "方案 A：增聘 1 名正職", "方案 B：增聘兼職"
table = pd.DataFrame({
    "項目": [
        "每月新增人事成本（含勞健保）",
        "每小時真實成本",
        "營業額每月要多做",
        "營業額要成長",
        "每天要多幾位客人",
        "營業額沒成長時的每工時營業額",
        "營業額沒成長時的每月淨利",
    ],
    name_a: [yuan(opt_a.added_cost), yuan(opt_a.hourly_cost), yuan(opt_a.extra_revenue),
             pct(opt_a.growth_rate), people(opt_a.extra_customers_per_day),
             f"{opt_a.splh_if_flat:,.0f} 元", yuan(opt_a.profit_if_flat)],
    name_b: [yuan(opt_b.added_cost), yuan(opt_b.hourly_cost), yuan(opt_b.extra_revenue),
             pct(opt_b.growth_rate), people(opt_b.extra_customers_per_day),
             f"{opt_b.splh_if_flat:,.0f} 元", yuan(opt_b.profit_if_flat)],
})
st.dataframe(table, width="stretch", hide_index=True)
st.caption(f"「每天要多幾位客人」＝ 營業額每月要多做 ÷ 每月營業天數 {store.open_days:g} 天 ÷ "
           f"平均客單價 {store.avg_ticket:,.1f} 元。")

# --- 圖表 ---------------------------------------------------------------------
label_color = "#F9FAFB" if st.context.theme.type == "dark" else "#31333F"


def splh_chart() -> alt.LayerChart:
    rows = [("現在", base.splh, COLOR_PLAN), ("增聘後，營業額沒成長", opt_a.splh_if_flat, COLOR_BAD)]
    if opt_a.extra_revenue is not None:
        hours = base.total_hours + calc.FT_MONTHLY_HOURS
        rows.append(("A 達到門檻時", (store.monthly_revenue + opt_a.extra_revenue) / hours, COLOR_MUTED))
        rows.append(("B 達到門檻時", (store.monthly_revenue + opt_b.extra_revenue) / hours, COLOR_MUTED))
    df = pd.DataFrame(rows, columns=["情境", "SPLH", "顏色"])
    df["標籤"] = df["SPLH"].map(lambda v: f"{v:,.0f}")
    lo, hi = base.target_splh * (1 - calc.SPLH_BAND), base.target_splh * (1 + calc.SPLH_BAND)
    x_max = max(df["SPLH"].max(), hi) * 1.15
    scale = alt.Scale(domain=[0, x_max], nice=False)
    band = alt.Chart(pd.DataFrame({"x1": [lo], "x2": [hi]})).mark_rect(
        color=COLOR_PLAN, opacity=0.15).encode(x=alt.X("x1:Q", scale=scale), x2="x2:Q")
    target = alt.Chart(pd.DataFrame({"x": [base.target_splh]})).mark_rule(
        color=COLOR_PLAN, strokeDash=[5, 4]).encode(x=alt.X("x:Q", scale=scale))
    bars = alt.Chart(df).mark_bar(height=22).encode(
        x=alt.X("SPLH:Q", scale=scale, title="每工時營業額（元）"),
        y=alt.Y("情境:N", sort=None, title=None, axis=alt.Axis(labelLimit=0)),
        color=alt.Color("顏色:N", scale=None),
        tooltip=["情境", alt.Tooltip("SPLH:Q", format=",.0f")],
    )
    text = bars.mark_text(align="left", dx=4, color=label_color).encode(text="標籤:N")
    return (band + target + bars + text).properties(
        title="每工時營業額（虛線＝目標）", height=220)


def customers_chart() -> alt.LayerChart:
    df = pd.DataFrame([
        ("A：1 名正職", opt_a.extra_customers_per_day, COLOR_PLAN),
        ("B：兼職", opt_b.extra_customers_per_day, COLOR_MUTED),
    ], columns=["方案", "每天多幾位客人", "顏色"])
    df["標籤"] = df["每天多幾位客人"].map(lambda v: f"{v:.1f} 位")
    bars = alt.Chart(df).mark_bar(height=28).encode(
        x=alt.X("每天多幾位客人:Q", title="每天要多幾位客人才不會少賺"),
        y=alt.Y("方案:N", sort=None, title=None, axis=alt.Axis(labelLimit=0)),
        color=alt.Color("顏色:N", scale=None),
        tooltip=["方案", alt.Tooltip("每天多幾位客人:Q", format=".1f")],
    )
    text = bars.mark_text(align="left", dx=4, color=label_color).encode(text="標籤:N")
    return (bars + text).properties(title="每天要多幾位客人", height=220)


g1, g2 = st.columns(2)
g1.altair_chart(splh_chart(), width="stretch")
g1.caption(f"虛線是目標 {base.target_splh:,.0f} 元，淡色帶是目標 ±10%（人手剛好的範圍）。"
           "增聘後兩個方案工時相同，營業額沒成長時的每工時營業額也相同。")
if opt_a.extra_customers_per_day is not None and opt_b.extra_customers_per_day is not None:
    g2.altair_chart(customers_chart(), width="stretch")
else:
    g2.info("每多賣 1 元沒有剩，或沒填客單價／營業天數，無法換算每天要多幾位客人。")

# --- 三、建議 -------------------------------------------------------------------
st.subheader("三、建議")


def cheaper() -> tuple[str, calc.HireOption]:
    if opt_b.added_cost < opt_a.added_cost:
        return "方案 B（兼職）", opt_b
    return "方案 A（正職）", opt_a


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
    label, best = cheaper()
    lines = [
        f"- 兩個方案工時相同，{label}每月成本較低，營業額要成長 {pct(best.growth_rate)}，"
        f"也就是每天多 {people(best.extra_customers_per_day)}客人才不會少賺。",
        f"- 方案 A 每小時 {yuan(opt_a.hourly_cost)}，方案 B 每小時 {yuan(opt_b.hourly_cost)}。"
        "兼職可以只排在尖峰時段，人手調度比較有彈性；正職比較穩定，訓練成本較低。",
    ]
    if base.status == calc.STATUS_TIGHT:
        st.warning(f"**可以考慮增聘。** 現在每工時營業額 {base.splh:,.0f} 元，"
                   f"比目標 {base.target_splh:,.0f} 元高出 10% 以上，現場可能已經忙不過來，"
                   "持續下去容易出餐變慢、員工離職。\n\n" + "\n".join(lines))
    else:
        st.success(f"**現在人手剛好，增聘前先想清楚營業額能不能跟上。** 現在每工時營業額 "
                   f"{base.splh:,.0f} 元，在目標 {base.target_splh:,.0f} 元的 ±10% 內。\n\n"
                   + "\n".join(lines)
                   + "\n- 如果沒把握每天多這麼多客人，先不要增聘，可以先調整現有人員的排班。")

if base.food_labor_rate > PRIME_COST_WARN:
    st.warning(f"食材＋人事已佔營業額 {pct(base.food_labor_rate)}，超過業界常用的 65% 提醒線，"
               "增聘前請特別留意成本。")

# --- 說明 -------------------------------------------------------------------------
with st.expander("計算方式、資料來源與限制"):
    st.markdown(f"""
**計算方式**
- 每工時營業額（SPLH）＝ 每月營業額 ÷ 每月總工時（正職每人 {calc.FT_MONTHLY_HOURS} 小時 ＋ 兼職總工時）
- 每小時真實人事成本 ＝（正職月薪 × 正職倍數 × 人數 ＋ 兼職時薪 × 工時 × 兼職倍數）÷ 每月總工時
- 目標每工時營業額 ＝ 每小時真實人事成本 ÷ 目標人事成本率
- 每多賣 1 元能留下的錢 ＝ 扣掉營業稅後的比例 − 食材成本率 − 其他變動成本率
- 營業額每月要多做 ＝ 新增人事成本 ÷ 每多賣 1 元能留下的錢
- 每天要多幾位客人 ＝ 營業額每月要多做 ÷ 每月營業天數 ÷ 平均客單價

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
