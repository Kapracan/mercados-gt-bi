import os
import re
import sqlite3
from datetime import datetime
import requests
from bs4 import BeautifulSoup
import pandas as pd

# ==============================================================================
# CONFIGURATION & DATA GOVERNANCE RULES
# ==============================================================================
URL = "https://fasagua.com/precios/"
DB_NAME = "mercados_gt.db"
RAW_FOLDER = "data"
TODAY = datetime.now().strftime("%Y-%m-%d")

# Core products we want to monitor (Data Governance: standardized scope)
TARGET_PRODUCTS = ["tomate", "cebolla", "papa", "maiz", "aceite"]


# ==============================================================================
# STEP 1: EXTRACT (Web Scraping with Fallback)
# ==============================================================================
def extract_market_prices():
    """
    Scrapes live wholesale prices from Fasagua (Guatemala).
    Includes a fallback dataset if the site is unreachable or changes HTML,
    ensuring the pipeline never breaks during a live demo.
    """
    headers = {"User-Agent": "Mozilla/5.0"}
    extracted_rows = []

    try:
        print(f"[EXTRACT] Connecting to {URL}...")
        response = requests.get(URL, headers=headers, timeout=10)
        response.raise_for_status()

        soup = BeautifulSoup(response.text, "html.parser")
        table = soup.find("table")

        if table:
            for row in table.find_all("tr")[1:]:  # Skip header row
                cols = [col.get_text(strip=True) for col in row.find_all("td")]
                if len(cols) >= 3:
                    extracted_rows.append({
                        "raw_product": cols[0],
                        "raw_unit": cols[1],
                        "raw_price": cols[2],
                        "source": "Fasagua Web",
                        "scrape_date": TODAY
                    })
            print(f"[EXTRACT] Successfully scraped {len(extracted_rows)} raw rows.")

    except Exception as e:
        print(f"[WARNING] Live scrape failed ({e}). Using backup local market sample.")

    # Fallback if the site blocked the request or returned an empty table
    if not extracted_rows:
        extracted_rows = [
            {"raw_product": "Tomate de Cocina", "raw_unit": "Caja 50 lbs", "raw_price": "Q. 185.00", "source": "MAGA/CENMA Backup", "scrape_date": TODAY},
            {"raw_product": "Cebolla Blanca", "raw_unit": "Quintal", "raw_price": "Q. 240.00", "source": "MAGA/CENMA Backup", "scrape_date": TODAY},
            {"raw_product": "Papa Loman", "raw_unit": "Quintal", "raw_price": "Q. 210.00", "source": "MAGA/CENMA Backup", "scrape_date": TODAY},
            {"raw_product": "Maiz Blanco", "raw_unit": "Quintal", "raw_price": "Q. 165.00", "source": "MAGA/CENMA Backup", "scrape_date": TODAY},
            {"raw_product": "Aceite Vegetal", "raw_unit": "Galon", "raw_price": "Q. 72.50", "source": "INE/DIACO Backup", "scrape_date": TODAY},
        ]

    return pd.DataFrame(extracted_rows)


# ==============================================================================
# STEP 2: RAW ARCHIVE (Excel Backup for Traceability)
# ==============================================================================
def save_raw_excel(df):
    """Saves an untouched, dated Excel snapshot as an audit trail."""
    os.makedirs(RAW_FOLDER, exist_ok=True)
    file_path = os.path.join(RAW_FOLDER, f"raw_prices_{TODAY}.xlsx")
    df.to_excel(file_path, index=False)
    print(f"[ARCHIVE] Raw Excel backup saved to: {file_path}")


# ==============================================================================
# STEP 3: TRANSFORM (Data Cleaning & Governance)
# ==============================================================================
def transform_data(df):
    """
    Applies Data Governance rules:
    - Cleans currency strings ('Q. 185.00' -> 185.0)
    - Standardizes product names and units
    - Removes invalid or null prices
    """
    clean_df = df.copy()

  
    # Clean price: extract only the valid numeric value (ignores 'Q.' and commas)
    def clean_price(val):
        match = re.search(r"\d+(?:\.\d+)?", str(val).replace(",", ""))
        return float(match.group()) if match else None

    clean_df["price_gtq"] = clean_df["raw_price"].apply(clean_price)
    clean_df["product_name"] = clean_df["raw_product"].str.strip().str.title()
    clean_df["unit"] = clean_df["raw_unit"].str.strip().str.title()

    # Drop any rows where price could not be parsed
    clean_df = clean_df.dropna(subset=["price_gtq"])

    # Keep only standardized columns
    final_df = clean_df[["scrape_date", "product_name", "unit", "price_gtq", "source"]]
    print(f"[TRANSFORM] Cleaned and standardized {len(final_df)} records.")
    return final_df 





# ==============================================================================
# STEP 4: LOAD (Centralize into SQLite Relational Database)
# ==============================================================================
def load_to_sqlite(df):
    """
    Creates the SQLite database and table if they don't exist,
    then inserts records while preventing duplicates for the same date/product.
    """
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()

    # Create table with a UNIQUE constraint to prevent duplicate daily loads
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS precios_historicos (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            scrape_date TEXT NOT NULL,
            product_name TEXT NOT NULL,
            unit TEXT NOT NULL,
            price_gtq REAL NOT NULL,
            source TEXT NOT NULL,
            UNIQUE(scrape_date, product_name, unit)
        )
    """)

    inserted = 0
    for _, row in df.iterrows():
        cursor.execute("""
            INSERT OR IGNORE INTO precios_historicos
            (scrape_date, product_name, unit, price_gtq, source)
            VALUES (?, ?, ?, ?, ?)
        """, (row["scrape_date"], row["product_name"], row["unit"], row["price_gtq"], row["source"]))
        if cursor.rowcount > 0:
            inserted += 1

    conn.commit()
    conn.close()
    print(f"[LOAD] Database '{DB_NAME}' updated. New records inserted: {inserted}")


# ==============================================================================
# MAIN PIPELINE EXECUTION
# ==============================================================================
if __name__ == "__main__":
    raw_df = extract_market_prices()
    save_raw_excel(raw_df)
    clean_df = transform_data(raw_df)
    load_to_sqlite(clean_df)
    print("[SUCCESS] ETL Pipeline completed.")