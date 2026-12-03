import os
import asyncio
import logging
from urllib.parse import quote

import aiohttp
from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.filters import Command
from aiogram.types import Message

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("market-tracker")

BOT_TOKEN = os.environ["BOT_TOKEN"]
SEE_API_KEY = os.environ["SEE_API_KEY"]
CHAT_ID = os.environ["CHAT_ID"]
# Fill these only after confirming the exact endpoint and response schema
# from your See.tg API dashboard/docs.
SEE_API_URL = os.getenv("SEE_API_URL", "").rstrip("/")
SEE_API_KEY_HEADER = os.getenv("SEE_API_KEY_HEADER", "Authorization")
SEE_API_KEY_PREFIX = os.getenv("SEE_API_KEY_PREFIX", "Bearer ")
POLL_SECONDS = int(os.getenv("POLL_SECONDS", "20"))

bot = Bot(BOT_TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
dp = Dispatcher()
seen = set()

def headers():
    return {SEE_API_KEY_HEADER: f"{SEE_API_KEY_PREFIX}{SEE_API_KEY}"}

def extract_listings(payload):
    """
    Adapt this function to the exact See.tg response.
    Expected normalized item:
      {
        "id": "unique-listing-id",
        "username": "@seller",
        "gift_url": "https://t.me/nft/...",
        "price": "12.5 TON"
      }
    """
    if isinstance(payload, list):
        return payload
    if isinstance(payload, dict):
        for key in ("listings", "items", "data", "results"):
            value = payload.get(key)
            if isinstance(value, list):
                return value
    return []

def format_listing(item):
    username = item.get("username") or item.get("owner_username") or "username недоступен"
    if username and not str(username).startswith("@") and username != "username недоступен":
        username = "@" + str(username)
    gift_url = item.get("gift_url") or item.get("url") or item.get("link") or ""
    price = item.get("price") or item.get("price_amount") or "цена недоступна"
    if not gift_url:
        gift_url = "ссылка недоступна"
    safe_user = str(username).replace("<", "&lt;").replace(">", "&gt;")
    safe_price = str(price).replace("<", "&lt;").replace(">", "&gt;")
    safe_url = str(gift_url).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    return f"🆕 <b>Новый листинг</b>\nЮзер: {safe_user}\nПодарок: {safe_url}\nЦена: {safe_price}"

async def poll_see(session):
    if not SEE_API_URL:
        log.error("SEE_API_URL is empty. Set the exact listing endpoint from See.tg docs.")
        return
    async with session.get(SEE_API_URL, headers=headers(), timeout=25) as resp:
        resp.raise_for_status()
        payload = await resp.json()
    for item in extract_listings(payload):
        listing_id = str(item.get("id") or item.get("gift_id") or item.get("gift_url") or "")
        if not listing_id or listing_id in seen:
            continue
        seen.add(listing_id)
        await bot.send_message(CHAT_ID, format_listing(item), disable_web_page_preview=True)

@dp.message(Command("start"))
async def start(message: Message):
    await message.answer(
        "Трекер запущен. Я отправляю новые объявления в этот личный чат, "
        "если See.tg API возвращает username, ссылку и цену."
    )

@dp.message(Command("status"))
async def status(message: Message):
    await message.answer(f"Работаю. Новых уникальных объявлений в памяти процесса: {len(seen)}")

async def main():
    if not SEE_API_URL:
        log.warning("SEE_API_URL not configured; Telegram bot starts, market polling is disabled.")
    async with aiohttp.ClientSession() as session:
        async def watcher():
            while True:
                try:
                    await poll_see(session)
                except asyncio.CancelledError:
                    raise
                except Exception:
                    log.exception("See.tg polling error")
                await asyncio.sleep(POLL_SECONDS)
        task = asyncio.create_task(watcher())
        try:
            await dp.start_polling(bot)
        finally:
            task.cancel()
            await bot.session.close()

if __name__ == "__main__":
    asyncio.run(main())
