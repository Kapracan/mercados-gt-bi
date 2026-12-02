import io
import os
import sqlite3
import matplotlib
matplotlib.use("Agg")  # Non-GUI backend so charts generate cleanly in the background
import matplotlib.pyplot as plt
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ApplicationBuilder, CommandHandler, CallbackQueryHandler, ContextTypes

# ==============================================================================
# CONFIGURATION
# ==============================================================================
DB_NAME = "mercados_gt.db"
BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "YOUR_TELEGRAM_TOKEN_HERE")


# ==============================================================================
# DATABASE HELPER FUNCTIONS
# ==============================================================================
def get_product_audit(product_keyword):
    """Fetches the latest audit metrics for one product from the SQL view."""
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    cursor.execute("""
        SELECT fecha, producto, unidad, precio_actual, promedio_30_dias,
               variacion_pct, estado_alerta, accion_recomendada
        FROM vista_auditoria_precios
        WHERE LOWER(producto) LIKE ?
        LIMIT 1
    """, (f"%{product_keyword.lower()}%",))
    row = cursor.fetchone()
    conn.close()
    return row


def get_product_history(product_name):
    """Fetches the full 30-day chronological price history for charting."""
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    cursor.execute("""
        SELECT scrape_date, price_gtq
        FROM precios_historicos
        WHERE product_name = ?
        ORDER BY scrape_date ASC
    """, (product_name,))
    rows = cursor.fetchall()
    conn.close()
    return rows


def get_active_alerts():
    """Fetches all products currently flagged as ALERTA or OPORTUNIDAD."""
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    cursor.execute("""
        SELECT producto, unidad, precio_actual, promedio_30_dias,
               variacion_pct, estado_alerta, accion_recomendada
        FROM vista_auditoria_precios
        WHERE estado_alerta IN ('ALERTA', 'OPORTUNIDAD')
        ORDER BY variacion_pct DESC
    """)
    rows = cursor.fetchall()
    conn.close()
    return rows


# ==============================================================================
# DATA VISUALIZATION (On-Demand 30-Day Trend Chart)
# ==============================================================================
def generate_trend_chart(product_name, unit, avg_30, status):
    """
    Generates a clean 30-day price trend PNG in memory (no temp files saved)
    with a dashed 30-day average reference line and highlighted latest price.
    """
    history = get_product_history(product_name)
    dates = [row[0][5:] for row in history]  # Format as MM-DD for readability
    prices = [row[1] for row in history]

    # Pick highlight color based on SQL audit status
    dot_color = "#d62728" if status == "ALERTA" else ("#1f77b4" if status == "OPORTUNIDAD" else "#2ca02c")

    fig, ax = plt.subplots(figsize=(8, 4.5), dpi=150)
    ax.plot(dates, prices, color="#2c3e50", linewidth=2, label="Precio Diario (GTQ)")
    ax.axhline(avg_30, color="#e67e22", linestyle="--", linewidth=1.8, label=f"Promedio 30d (Q{avg_30:.2f})")

    # Highlight today's price point
    ax.scatter([dates[-1]], [prices[-1]], color=dot_color, s=90, zorder=5, label=f"Hoy: Q{prices[-1]:.2f} ({status})")

    ax.set_title(f"Tendencia 30 Días: {product_name} ({unit})", fontsize=13, fontweight="bold", pad=12)
    ax.set_ylabel("Precio (GTQ)", fontsize=10)
    ax.grid(True, linestyle=":", alpha=0.6)
    ax.legend(loc="best", frameon=True)

    # Show every 5th date label so the X-axis stays clean
    step = max(1, len(dates) // 6)
    ax.set_xticks(range(0, len(dates), step))
    ax.set_xticklabels([dates[i] for i in range(0, len(dates), step)], rotation=30, ha="right")

    plt.tight_layout()

    # Save chart to an in-memory buffer for Telegram
    buf = io.BytesIO()
    plt.savefig(buf, format="png")
    buf.seek(0)
    plt.close(fig)
    return buf


# ==============================================================================
# TELEGRAM MENU & COMMAND HANDLERS
# ==============================================================================
def build_main_menu(chart_keyword=None):
    """Builds the interactive keyboard; optionally adds a Chart button for the active product."""
    keyboard = []
    if chart_keyword:
        keyboard.append([InlineKeyboardButton("📈 Ver Gráfica (30 días)", callback_data=f"chart_{chart_keyword}")])

    keyboard.extend([
        [
            InlineKeyboardButton("🍅 Tomate", callback_data="prod_tomate"),
            InlineKeyboardButton("🧅 Cebolla", callback_data="prod_cebolla"),
        ],
        [
            InlineKeyboardButton("🥔 Papa", callback_data="prod_papa"),
            InlineKeyboardButton("🌽 Maíz", callback_data="prod_maiz"),
        ],
        [
            InlineKeyboardButton("🛢️ Aceite", callback_data="prod_aceite"),
            InlineKeyboardButton("🚨 Ver Alertas", callback_data="ver_alertas"),
        ],
    ])
    return InlineKeyboardMarkup(keyboard)


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    welcome_msg = (
        "🇬🇹 *Monitor de Precios — Mercados Guatemala (BI)*\n\n"
        "Selecciona un producto para consultar su precio actual, "
        "comparación contra el promedio de 30 días y recomendación de compra:"
    )
    await update.message.reply_text(welcome_msg, parse_mode="Markdown", reply_markup=build_main_menu())


async def alertas_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(format_alerts_message(), parse_mode="Markdown", reply_markup=build_main_menu())


def format_alerts_message():
    alerts = get_active_alerts()
    if not alerts:
        return "🟢 *Sin alertas activas.* Todos los productos se mantienen dentro del rango normal."

    lines = ["🚨 *REPORTE AUTOMATIZADO DE ALERTAS (±15%)*\n"]
    for prod, unit, actual, avg30, var_pct, status, action in alerts:
        icon = "🔴" if status == "ALERTA" else "🔵"
        sign = "+" if var_pct > 0 else ""
        lines.append(
            f"{icon} *{prod}* ({unit})\n"
            f"   • Precio Hoy: *Q{actual:.2f}* (Prom 30d: Q{avg30:.2f})\n"
            f"   • Variación: *{sign}{var_pct:.1f}%* — `{status}`\n"
            f"   • Acción: _{action}_\n"
        )
    return "\n".join(lines)


async def send_or_edit(query, text, reply_markup):
    """Edita el mensaje si es texto; si viene de una foto (gráfica), envía un mensaje nuevo."""
    if query.message.text:
        await query.edit_message_text(
            text=text,
            parse_mode="Markdown",
            reply_markup=reply_markup
        )
    else:
        await query.message.reply_text(
            text=text,
            parse_mode="Markdown",
            reply_markup=reply_markup
        )


async def button_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    if query.data == "ver_alertas":
        await send_or_edit(query, format_alerts_message(), build_main_menu())

    elif query.data.startswith("prod_"):
        keyword = query.data.replace("prod_", "")
        row = get_product_audit(keyword)
        if row:
            fecha, prod, unit, actual, avg30, var_pct, status, action = row
            icon = "🔴" if status == "ALERTA" else ("🔵" if status == "OPORTUNIDAD" else "🟢")
            sign = "+" if var_pct > 0 else ""
            response_text = (
                f"{icon} *{prod}* ({unit})\n"
                f"📅 Fecha: `{fecha}`\n\n"
                f"💵 *Precio Actual:* Q{actual:.2f}\n"
                f"📊 *Promedio 30 días:* Q{avg30:.2f}\n"
                f"📈 *Variación:* {sign}{var_pct:.1f}%\n"
                f"🏷️ *Estado:* `{status}`\n"
                f"💡 *Acción Recomendada:* _{action}_"
            )
            await send_or_edit(query, response_text, build_main_menu(chart_keyword=keyword))
        else:
            await send_or_edit(query, "⚠️ No se encontraron datos.", build_main_menu())

    elif query.data.startswith("chart_"):
        keyword = query.data.replace("chart_", "")
        row = get_product_audit(keyword)
        if row:
            fecha, prod, unit, actual, avg30, var_pct, status, action = row
            chart_buf = generate_trend_chart(prod, unit, avg30, status)
            caption = f"📈 *{prod}* — Tendencia 30 días\nEstado: `{status}` | Acción: _{action}_"
            await query.message.reply_photo(
                photo=chart_buf,
                caption=caption,
                parse_mode="Markdown",
                reply_markup=build_main_menu()
            )

# ==============================================================================
# MAIN BOT EXECUTION
# ==============================================================================
if __name__ == "__main__":
    print("[BOT] Starting Mercados GT BI Bot (with Trend Charts)... Press Ctrl+C to stop.")
    app = ApplicationBuilder().token(BOT_TOKEN).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("alertas", alertas_command))
    app.add_handler(CallbackQueryHandler(button_handler))

    app.run_polling()