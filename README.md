# 🇬🇹 Mercados GT — End-to-End Business Intelligence & Process Automation

An end-to-end Business Intelligence, Data Governance, and Process Automation portfolio project designed to monitor wholesale agricultural market prices in Guatemala, detect cost anomalies automatically, and deliver executive insights via **Power BI** and **Telegram**.

## 🏗️ Architecture & Workflow
`Web Source (FASAGUA)` ➔ `Python ETL (Cleaning & Excel Backup)` ➔ `SQLite (Single Source of Truth)` ➔ `SQL Audit View (±15% Variance Logic)` ➔ `Power BI Executive Dashboard & Telegram Bot`

## 🚀 Key Features
* **Data Engineering & Governance (`etl_precios.py`):** Automated extraction, Guatemalan currency standardization (`Q.`), daily raw Excel backups for traceability, and deduplicated loading into SQLite (`mercados_gt.db`).
* **Automated SQL Auditing (`setup_audit.py`):** A centralized SQL View (`vista_auditoria_precios`) that compares daily prices against a 30-day moving average and automatically flags **`ALERTA` (+15%)** or **`OPORTUNIDAD` (-15%)** with recommended purchasing actions.
* **Process Automation (`bot_precios.py`):** An interactive Telegram bot (`@ElMercadoGT_Bot`) that queries the live SQLite view on demand and generates 30-day trend charts using `matplotlib`.
* **Executive BI Dashboard (`Dashboard_Mercados_GT.pbix`):** A 1-to-Many relational model in Power BI featuring custom DAX measures, interactive product slicers, trend/variance charts, and conditional formatting.

## 📊 Dashboard & Bot Preview

### Power BI Executive Dashboard
![Power BI Dashboard](assets/dashboard_pbi.png)

### Telegram Bot & On-Demand Trend Charts
![Telegram Bot](assets/telegram_bot.png)

## 🛠️ How to Run Locally
1. Install dependencies:
   ```bash
   pip install -r requirements.txt