import os
import sqlite3
from datetime import datetime, timedelta, timezone

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application, CommandHandler, CallbackQueryHandler, MessageHandler,
    ContextTypes, filters,
)

DB_PATH = os.getenv("DB_PATH", "offers.db")
TOKEN = os.getenv("BOT_TOKEN")

DISCLAIMER = (
    "⚠️ ДЕМО-СИМУЛЯТОР. Все предложения и подтверждения здесь учебные. "
    "Никакие NFT, Telegram Stars или деньги не передаются."
)

def db():
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    return con

def init_db():
    with db() as con:
        con.execute("""
            CREATE TABLE IF NOT EXISTS offers (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                owner_id INTEGER NOT NULL,
                owner_name TEXT NOT NULL,
                give_item TEXT NOT NULL,
                want_item TEXT NOT NULL,
                note TEXT DEFAULT '',
                expires_at TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'open',
                accepted_by INTEGER
            )
        """)

def main_menu():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("➕ Создать DEMO-предложение", callback_data="create")],
        [InlineKeyboardButton("📋 Каталог предложений", callback_data="catalog")],
        [InlineKeyboardButton("📦 Мои предложения", callback_data="mine")],
    ])

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.clear()
    await update.message.reply_text(
        "🤖 NFT BOT — демонстрационный обменник\n\n" + DISCLAIMER,
        reply_markup=main_menu()
    )

async def show_catalog(query):
    now = datetime.now(timezone.utc).isoformat()
    with db() as con:
        rows = con.execute(
            "SELECT * FROM offers WHERE status='open' AND expires_at>? ORDER BY id DESC LIMIT 20",
            (now,)
        ).fetchall()
    if not rows:
        await query.edit_message_text("Пока нет открытых DEMO-предложений.", reply_markup=main_menu())
        return
    for row in rows:
        text = (
            f"🧪 DEMO №{row['id']}\n"
            f"Автор: {row['owner_name']}\n"
            f"Отдаёт: {row['give_item']}\n"
            f"Хочет: {row['want_item']}\n"
            f"Условия: {row['note'] or 'не указаны'}\n\n"
            f"{DISCLAIMER}"
        )
        keyboard = InlineKeyboardMarkup([[
            InlineKeyboardButton("Принять DEMO", callback_data=f"accept:{row['id']}")
        ]])
        await query.message.reply_text(text, reply_markup=keyboard)
    await query.message.reply_text("Это весь доступный каталог.", reply_markup=main_menu())

async def show_mine(query, user_id):
    with db() as con:
        rows = con.execute(
            "SELECT * FROM offers WHERE owner_id=? ORDER BY id DESC LIMIT 20", (user_id,)
        ).fetchall()
    if not rows:
        await query.edit_message_text("У тебя пока нет предложений.", reply_markup=main_menu())
        return
    for row in rows:
        text = (
            f"DEMO №{row['id']} — {row['status']}\n"
            f"Отдаёшь: {row['give_item']}\nХочешь: {row['want_item']}"
        )
        buttons = []
        if row["status"] == "open":
            buttons.append(InlineKeyboardButton("Закрыть", callback_data=f"close:{row['id']}"))
        await query.message.reply_text(
            text, reply_markup=InlineKeyboardMarkup([buttons]) if buttons else None
        )
    await query.message.reply_text(DISCLAIMER, reply_markup=main_menu())

async def begin_create(query, context):
    context.user_data["step"] = "give"
    await query.edit_message_text("Что предлагаешь в DEMO-обмене? Напиши название NFT или предмета.")

async def handle_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    step = context.user_data.get("step")
    value = update.message.text.strip()
    if not step:
        await update.message.reply_text("Выбери действие в меню.", reply_markup=main_menu())
        return
    if step == "give":
        context.user_data["give_item"] = value[:100]
        context.user_data["step"] = "want"
        await update.message.reply_text("Что хочешь получить взамен? Напиши название NFT или «Звёзды (DEMO)».")
    elif step == "want":
        context.user_data["want_item"] = value[:100]
        context.user_data["step"] = "note"
        await update.message.reply_text("Условия или комментарий? Напиши текст или отправь — если условий нет.")
    elif step == "note":
        note = "" if value == "—" else value[:300]
        context.user_data["note"] = note
        context.user_data["step"] = "expiry"
        await update.message.reply_text(
            "Сколько действует предложение?",
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("1 час", callback_data="expiry:1"),
                 InlineKeyboardButton("24 часа", callback_data="expiry:24"),
                 InlineKeyboardButton("48 часов", callback_data="expiry:48")]
            ])
        )

async def callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    data = q.data
    user = q.from_user

    if data == "create":
        await begin_create(q, context)
    elif data == "catalog":
        await show_catalog(q)
    elif data == "mine":
        await show_mine(q, user.id)
    elif data.startswith("expiry:"):
        hours = int(data.split(":")[1])
        expires = (datetime.now(timezone.utc) + timedelta(hours=hours)).isoformat()
        with db() as con:
            con.execute(
                """INSERT INTO offers(owner_id, owner_name, give_item, want_item, note, expires_at)
                   VALUES(?,?,?,?,?,?)""",
                (user.id, user.full_name[:80], context.user_data.get("give_item", ""),
                 context.user_data.get("want_item", ""), context.user_data.get("note", ""), expires)
            )
        context.user_data.clear()
        await q.edit_message_text("✅ DEMO-предложение опубликовано в общем каталоге.\n\n" + DISCLAIMER)
        await q.message.reply_text("Главное меню:", reply_markup=main_menu())
    elif data.startswith("accept:"):
        offer_id = int(data.split(":")[1])
        with db() as con:
            row = con.execute("SELECT * FROM offers WHERE id=?", (offer_id,)).fetchone()
            if not row or row["status"] != "open":
                await q.edit_message_text("Это предложение уже закрыто или недоступно.")
                return
            if row["owner_id"] == user.id:
                await q.edit_message_text("Нельзя принять собственное предложение.")
                return
            con.execute(
                "UPDATE offers SET status='accepted_demo', accepted_by=? WHERE id=? AND status='open'",
                (user.id, offer_id)
            )
        await q.edit_message_text(
            f"🧪 DEMO-принятие предложения №{offer_id} зарегистрировано.\n"
            "Это только демонстрация: никакие активы или деньги не передаются.\n\n" + DISCLAIMER
        )
    elif data.startswith("close:"):
        offer_id = int(data.split(":")[1])
        with db() as con:
            con.execute(
                "UPDATE offers SET status='closed' WHERE id=? AND owner_id=? AND status='open'",
                (offer_id, user.id)
            )
        await q.edit_message_text("Предложение закрыто.")
    else:
        await q.edit_message_text("Неизвестное действие.", reply_markup=main_menu())

def main():
    if not TOKEN:
        raise RuntimeError("Укажи BOT_TOKEN в переменных окружения.")
    init_db()
    app = Application.builder().token(TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CallbackQueryHandler(callback))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_text))
    app.run_polling()

if __name__ == "__main__":
    main()
