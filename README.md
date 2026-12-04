# 餐飲門市人事成本最適資源配置系統 (M-System)

[![Streamlit App](https://static.streamlit.io/badges/streamlit_badge_black_white.svg)](https://catering-labor-allocation-engine.streamlit.app/)
> **線上互動系統**：https://catering-labor-allocation-engine.streamlit.app/

## 專案概述

餐飲門市常見的問題是：「多請一個人，到底划不划算？」人手不夠會拖垮服務，但多請一個人，每個月就多一筆固定成本，營業額沒跟上，淨利反而被稀釋。

M-System 用兩種資料回答這個問題：

- **產業資料**：經濟部《餐飲業經營實況調查》2015–2024 年的收支結構與經營困境，以及勞動部 2015–2026 年的基本工資。
- **門市資料**：作者經營的連鎖早午餐門市，2025/04–2026/03 共 270 個營業日的 POS 彙總報表（按月份、平假日、時段整理）。

使用者輸入門市的營收、成本與人力，系統算出「增聘一位正職或兼職後，營業額至少要成長到多少，淨利才不會變少」。

## 系統計算什麼

- **SPLH（每工時營業額）**：營業額 ÷ 總工時，判斷現有人力是太鬆、剛好，還是太緊。
- **R1 損益門檻**：增聘後要維持原本淨利，每月營業額最少要多少。計算時考慮營業稅：月營業額未達 20 萬元課 1%，達 20 萬元改課 5%，所以門檻要分段計算。
- **實際人事成本**：薪資之外，自動加計雇主要負擔的勞健保等法定費用（正職、兼職分別乘上不同倍數），並以當年度基本工資為薪資下限。

## 資料流程

```mermaid
flowchart LR
   subgraph S1["1. 原始資料"]
       direction TB
       A1["門市 POS 彙總報表<br/>Excel，270 個營業日"]
       A2["勞動部基本工資<br/>CSV，2015–2026"]
       A3["經濟部調查報告<br/>PDF，17 份"]
   end

   subgraph S2["2. Python 清理"]
       direction TB
       B1["etl_store_benchmark.py<br/>月份 / 平假日 / 時段"]
       B2["build_database.py<br/>PDF 表格解析、工資指數化"]
   end

   subgraph S3["3. 產出"]
       direction TB
       C1["data/processed/<br/>6 份乾淨 CSV"]
       C2[("data/db/catering_benchmark.db<br/>SQLite：6 張表＋1 個分析視圖")]
   end

   subgraph S4["4. 使用"]
       direction TB
       D1["Streamlit 系統<br/>讀取 CSV"]
       D2["Tableau 視覺化<br/>讀取 CSV"]
   end

   A1 --> B1
   A2 --> B2
   A3 --> B2
   B1 --> C1
   B1 --> C2
   B2 --> C1
   B2 --> C2
   C1 --> D1
   C1 --> D2
```

1. **PDF 表格解析**：經濟部的報告是 PDF，表格跨頁、同一列的文字常常上下差 1–4 點而斷開。程式依每個字的座標，把高度相近的字合併成同一列，再由左到右排序，最後依產業代碼（56、561、562 等）取出數字。
2. **口徑標記**：2018 年起，經濟部改用營所稅資料推估，前後年度不能直接比較，所以每一筆都標記屬於哪一個時期，分析視圖只取 2018 年以後。
3. **基本工資**：勞動部公告的是不定期的調整日期，程式整理成每年一筆，並以 2015 年為 100 計算指數。
4. **筆數檢查**：收支結構必須剛好 24 筆（8 年 × 3 業別）、經營困境 45 筆（9 年 × 5 類），不對就停止並報錯，避免 PDF 解析錯誤卻沒發現。

## SQLite 資料庫內容

| 名稱 | 種類 | 內容 |
|---|---|---|
| fact_cost_structure | 資料表 | 經濟部收支結構，24 筆 |
| fact_operating_obstacles | 資料表 | 經濟部經營困境調查，45 筆 |
| dim_minimum_wage | 資料表 | 基本工資與指數，每年 1 筆 |
| fact_store_monthly | 資料表 | 門市每月營收與毛利，12 筆 |
| fact_store_day_type | 資料表 | 門市平日 / 假日比較，2 筆 |
| fact_store_timeslots | 資料表 | 門市各時段營收與來客，5 筆 |
| vw_catering_benchmark_mart | 視圖（SQL） | 餐館業、飲料店業 2018 年以後的平均成本率與 2024 年數值 |

分析視圖的 SQL 寫在 `src/etl/build_database.py`，用 `GROUP BY` 依業別計算平均，並用 `CASE WHEN` 取出 2024 年的數值。

## 執行方式

```bash
pip install -r requirements.txt
python src/etl/build_database.py        # 1. 解析 PDF 與工資，重建資料庫（會先刪除舊的資料庫）
python src/etl/etl_store_benchmark.py   # 2. 加入門市資料（一定要在第 1 步之後執行）
python src/etl/test_pipeline.py         # 3. 檢查資料庫與 CSV（6 項測試）
streamlit run src/app/app.py            # 4. 開啟互動系統
```

## 目錄結構

```text
catering-labor-allocation-engine/
├── data/
│   ├── raw/                                         # 原始資料（不修改）
│   │   ├── 20XX_m2_cost_structure_raw.pdf           # 經濟部收支結構（8 份）
│   │   ├── 20XX_m2_operating_obstacles_raw.pdf      # 經濟部經營困境（9 份）
│   │   ├── T07_m3_minimum_wage_monthly_raw.csv      # 勞動部基本工資公告
│   │   └── 作者門市門市營運績效分析總表_2025-2026.xlsx  # 門市 POS 彙總報表
│   ├── db/
│   │   └── catering_benchmark.db                    # SQLite 資料庫
│   └── processed/                                   # 6 份乾淨 CSV（Streamlit 與 Tableau 使用）
├── docs/
│   └── pitch/
│       └── M-System.pdf                             # 結訓發表簡報
└── src/
    ├── etl/
    │   ├── build_database.py                        # 解析 PDF 與工資、建立資料庫與分析視圖
    │   ├── etl_store_benchmark.py                   # 清理門市 Excel，寫入資料庫與 CSV
    │   └── test_pipeline.py                         # 資料庫與 CSV 檢查（6 項測試）
    └── app/
        └── app.py                                   # Streamlit 互動系統
```

## 目前的限制與下一步

這是學習用的版本，以下是已知的不足，以及在正式環境會怎麼改：

- **資料表之間沒有設定關聯欄位**：表名雖然用 fact / dim 區分，但事實表和維度表之間沒有主鍵、外鍵。下一步是加上年度、業別等關聯欄位，讓不同資料表可以用 JOIN 合併查詢。
- **每次都整個重建**：`build_database.py` 每次執行都刪掉資料庫重新建立。正式環境應改成只處理新增的資料（增量載入）。
- **沒有排程與失敗通知**：目前手動執行。正式環境應排程每天自動執行，失敗時通知負責人。
- **系統讀的是 CSV**：Streamlit 與 Tableau 目前讀取 CSV，資料庫主要用來保存整理好的資料與分析視圖。下一步是讓系統直接從資料庫查詢。
- **門市資料只有一間店**：門市資料是一間店的月彙總，不是逐筆交易，結果適合作為參考，不能直接套用到其他門市。
