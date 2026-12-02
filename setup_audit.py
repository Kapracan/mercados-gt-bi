import sqlite3
import random
from datetime import datetime, timedelta

DB_NAME = "mercados_gt.db"

# ==============================================================================
# STEP 1: SEED 30 DAYS OF HISTORICAL BASELINE DATA
# ==============================================================================
def seed_historical_data(conn):
    """
    Populates the previous 30 days of realistic Guatemalan market prices.
    This gives our SQL Audit View and Power BI Trend Chart real history
    to compare against today's prices (2026-12-01).
    """
    cursor = conn.cursor()

    # Baseline 30-day average prices (GTQ) for each product
    # Notice: Today's Tomate (Q185) is >15% ABOVE Q150 -> Triggers RED ALERT
    # Notice: Today's Papa (Q210) is >15% BELOW Q255 -> Triggers BUYING OPPORTUNITY
    baselines = [
        ("Tomate De Cocina", "Caja 50 Lbs", 150.00),
        ("Cebolla Blanca", "Quintal", 235.00),
        ("Papa Loman", "Quintal", 255.00),
        ("Maiz Blanco", "Quintal", 162.00),
        ("Aceite Vegetal", "Galon", 71.00),
    ]

    today = datetime.now()
    random.seed(42)  # Keeps the generated history consistent every time
    inserted = 0

    for days_ago in range(1, 31):
        date_str = (today - timedelta(days=days_ago)).strftime("%Y-%m-%d")
        for product, unit, base_price in baselines:
            # Add small realistic daily market fluctuation (-4% to +4%)
            daily_price = round(base_price * random.uniform(0.96, 1.04), 2)
            cursor.execute("""
                INSERT OR IGNORE INTO precios_historicos
                (scrape_date, product_name, unit, price_gtq, source)
                VALUES (?, ?, ?, ?, ?)
            """, (date_str, product, unit, daily_price, "Historical Baseline (INE/MAGA)"))
            if cursor.rowcount > 0:
                inserted += 1

    conn.commit()
    print(f"[HISTORY] Seeded {inserted} historical records (30-day window).")


# ==============================================================================
# STEP 2: CREATE AUTOMATED SQL AUDIT VIEW (Business Analytics & Governance)
# ==============================================================================
def create_audit_view(conn):
    """
    Creates a SQL View ('vista_auditoria_precios') inside SQLite.
    Power BI and Telegram will both query this single view instead of
    recalculating business logic manually.
    """
    cursor = conn.cursor()

    cursor.execute("DROP VIEW IF EXISTS vista_auditoria_precios;")

    cursor.execute("""
        CREATE VIEW vista_auditoria_precios AS
        WITH latest_date AS (
            SELECT MAX(scrape_date) AS max_date FROM precios_historicos
        ),
        today_prices AS (
            SELECT product_name, unit, price_gtq AS precio_actual, scrape_date
            FROM precios_historicos
            WHERE scrape_date = (SELECT max_date FROM latest_date)
        ),
        avg_30_days AS (
            SELECT
                product_name,
                unit,
                ROUND(AVG(price_gtq), 2) AS promedio_30_dias
            FROM precios_historicos
            WHERE scrape_date < (SELECT max_date FROM latest_date)
            GROUP BY product_name, unit
        )
        SELECT
            t.scrape_date AS fecha,
            t.product_name AS producto,
            t.unit AS unidad,
            t.precio_actual,
            a.promedio_30_dias,
            ROUND(((t.precio_actual - a.promedio_30_dias) / a.promedio_30_dias) * 100, 2) AS variacion_pct,
            CASE
                WHEN ((t.precio_actual - a.promedio_30_dias) / a.promedio_30_dias) * 100 >= 15 THEN 'ALERTA'
                WHEN ((t.precio_actual - a.promedio_30_dias) / a.promedio_30_dias) * 100 <= -15 THEN 'OPORTUNIDAD'
                ELSE 'NORMAL'
            END AS estado_alerta,
            CASE
                WHEN ((t.precio_actual - a.promedio_30_dias) / a.promedio_30_dias) * 100 >= 15 THEN 'Delay bulk order / check alt supplier'
                WHEN ((t.precio_actual - a.promedio_30_dias) / a.promedio_30_dias) * 100 <= -15 THEN 'Lock in extra stock (price drop)'
                ELSE 'Standard purchase'
            END AS accion_recomendada
        FROM today_prices t
        JOIN avg_30_days a
            ON t.product_name = a.product_name AND t.unit = a.unit
        ORDER BY variacion_pct DESC;
    """)

    conn.commit()
    print("[SQL AUDIT] View 'vista_auditoria_precios' created successfully.")


# ==============================================================================
# STEP 3: PREVIEW THE AUTOMATED AUDIT TABLE
# ==============================================================================
def preview_audit(conn):
    cursor = conn.cursor()
    rows = cursor.execute("SELECT * FROM vista_auditoria_precios;").fetchall()

    print("\n--- LIVE AUTOMATED AUDIT REPORT ---")
    print(f"{'PRODUCTO':<18} | {'ACTUAL':>8} | {'PROM 30D':>8} | {'VAR %':>7} | {'ESTADO':<11} | {'ACCION'}")
    print("-" * 92)
    for r in rows:
        print(f"{r[1]:<18} | Q{r[3]:>7.2f} | Q{r[4]:>7.2f} | {r[5]:>6.1f}% | {r[6]:<11} | {r[7]}")


if __name__ == "__main__":
    conn = sqlite3.connect(DB_NAME)
    seed_historical_data(conn)
    create_audit_view(conn)
    preview_audit(conn)
    conn.close()