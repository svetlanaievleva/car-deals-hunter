"""
Листоноша: надсилає звіт (report.txt) у Telegram.

Налаштування:
- TELEGRAM_BOT_TOKEN — пароль бота (сейф Secrets);
- TELEGRAM_CHAT_ID   — куди надсилати. Можна кілька адрес через кому.
                       Робот складає її з двох частин:
                       адреса каналу (Variables) + номер особистого чату (Secrets:
                       TELEGRAM_PERSONAL_CHAT_ID). Порожні частини пропускаються.

Якщо налаштувань ще немає — чесно пише про це і нічого не ламає.
"""

import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

token = os.environ.get("TELEGRAM_BOT_TOKEN")
chats = [c.strip() for c in os.environ.get("TELEGRAM_CHAT_ID", "").split(",") if c.strip()]
if not token or not chats:
    print("Telegram ще не налаштовано (немає TELEGRAM_BOT_TOKEN або TELEGRAM_CHAT_ID) — звіт не надіслано.")
    sys.exit(0)

text = open(sys.argv[1] if len(sys.argv) > 1 else "report.txt", encoding="utf-8").read().strip()
failed = 0
for number, chat in enumerate(chats, start=1):
    body = urllib.parse.urlencode({"chat_id": chat, "text": text, "disable_web_page_preview": "true"}).encode()
    try:
        with urllib.request.urlopen(f"https://api.telegram.org/bot{token}/sendMessage", data=body, timeout=30) as answer:
            json.load(answer)
        print(f"Адреса {number} з {len(chats)}: звіт надіслано.")
    except urllib.error.HTTPError as error:
        failed += 1
        print(f"Адреса {number} з {len(chats)}: ПОМИЛКА від Telegram ({error.code}):", json.load(error).get("description", ""))

sys.exit(1 if failed else 0)
