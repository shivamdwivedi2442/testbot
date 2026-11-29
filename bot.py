# © Shivam Coder
import os
import sys
import random
import asyncio
import logging
import httpx
from dotenv import load_dotenv
from telegram import Update, ReplyKeyboardMarkup
from telegram.ext import Application, CommandHandler, MessageHandler, filters, ContextTypes
from telegram.error import Forbidden, BadRequest

load_dotenv()

TOKEN = os.getenv("BOT_TOKEN")
SHAYARI_API = os.getenv("SHAYARI_API_URL")

if not TOKEN:
    print("BOT_TOKEN env me nahi mila.", file=sys.stderr)
    sys.exit(1)

if not SHAYARI_API:
    print("SHAYARI_API_URL env me nahi mila.", file=sys.stderr)
    sys.exit(1)

INTERVAL_SEC = 10

# Message box ke neeche wale buttons
START_BTN = "▶️ Start"
STOP_BTN = "⏹ Stop"

KEYBOARD = ReplyKeyboardMarkup(
    [[START_BTN, STOP_BTN]],
    resize_keyboard=True,
    is_persistent=True,
)

running: dict[int, asyncio.Task] = {}  # chatId -> asyncio Task

TEXT_KEYS = ["content", "shayari", "quote", "text", "message", "body"]
AUTHOR_KEYS = ["author", "writer", "by"]


def pick(obj: dict, keys: list[str]) -> str | None:
    for k in keys:
        val = obj.get(k)
        if isinstance(val, str) and val.strip():
            return val.strip()
    return None


def extract(data) -> dict | None:
    if isinstance(data, str):
        return {"text": data.strip(), "author": None}

    if isinstance(data, list):
        return extract(random.choice(data)) if data else None

    if isinstance(data, dict):
        # PoetryDB: { title, author, lines: [...] } -> poem me se 2-4 lines uthao
        if isinstance(data.get("lines"), list):
            lines = [l.strip() for l in data["lines"] if isinstance(l, str) and l.strip()]
            if not lines:
                return None
            n = min(len(lines), random.randint(2, 4))  # 2 se 4 lines
            start = random.randint(0, len(lines) - n)
            return {
                "text": "\n".join(lines[start : start + n]),
                "author": data.get("author") or None,
            }

        text = pick(data, TEXT_KEYS)
        if text:
            return {"text": text, "author": pick(data, AUTHOR_KEYS)}

        for k in ["data", "result", "results", "quote"]:
            if k in data and data[k] is not None:
                inner = extract(data[k])
                if inner:
                    return inner

    return None


async def fetch_shayari() -> dict:
    async with httpx.AsyncClient(timeout=8.0) as client:
        r = await client.get(SHAYARI_API, headers={"Accept": "application/json"})
        r.raise_for_status()
        try:
            data = r.json()
        except Exception:
            data = r.text

        s = extract(data)
        if not s or not s.get("text"):
            raise ValueError("Shayari nahi mili")
        return s


def stop_chat(chat_id: int) -> bool:
    task = running.pop(chat_id, None)
    if task is None:
        return False
    task.cancel()
    return True


async def send_shayari(bot, chat_id: int):
    try:
        s = await fetch_shayari()
        if chat_id not in running:
            return  # stop ke baad na bhejo
        msg_text = f"{s['text']}\n\n— {s['author']}" if s.get("author") else s["text"]
        await bot.send_message(chat_id=chat_id, text=msg_text, reply_markup=KEYBOARD)
    except (Forbidden, BadRequest):
        stop_chat(chat_id)  # user ne bot block kiya
    except Exception as err:
        print(f"sendShayari error: {err}", file=sys.stderr)


async def shayari_loop(bot, chat_id: int):
    try:
        while chat_id in running:
            await asyncio.sleep(INTERVAL_SEC)
            if chat_id not in running:
                break
            await send_shayari(bot, chat_id)
    except asyncio.CancelledError:
        pass


async def handle_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    if chat_id in running:
        await context.bot.send_message(
            chat_id=chat_id,
            text="Already chal raha hoon ❤️ Rokne ke liye ⏹ Stop dabao.",
            reply_markup=KEYBOARD,
        )
        return

    # Task pehle register karo taaki double click se do loop na bane
    task = asyncio.create_task(shayari_loop(context.bot, chat_id))
    running[chat_id] = task

    await context.bot.send_message(chat_id=chat_id, text="I love you ❤️", reply_markup=KEYBOARD)
    await send_shayari(context.bot, chat_id)  # pehli shayari turant


async def handle_stop(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    was_running = stop_chat(chat_id)
    text = (
        "Band kar diya. Phir se shuru karne ke liye ▶️ Start dabao."
        if was_running
        else "Abhi kuch chal nahi raha. ▶️ Start dabao."
    )
    await context.bot.send_message(chat_id=chat_id, text=text, reply_markup=KEYBOARD)


# /start -> sirf buttons wala menu dikhao
async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await context.bot.send_message(
        chat_id=update.effective_chat.id,
        text="Shayari shuru karne ke liye neeche ▶️ Start dabao 👇",
        reply_markup=KEYBOARD,
    )


# Buttons dabane par Telegram wahi text message bhejta hai
async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.message or not update.message.text:
        return
    text = update.message.text
    if text == START_BTN:
        await handle_start(update, context)
    elif text == STOP_BTN:
        await handle_stop(update, context)


def main():
    logging.basicConfig(level=logging.ERROR)
    app = Application.builder().token(TOKEN).build()

    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(CommandHandler("stop", handle_stop))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))

    print("Shayari Telegram bot chal raha hai...")
    app.run_polling()


if __name__ == "__main__":
    main()
