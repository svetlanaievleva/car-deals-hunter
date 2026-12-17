"""
Листоноша: надсилає звіт (report.txt) у Telegram.
Налаштування: TELEGRAM_BOT_TOKEN (сейф Secrets), TELEGRAM_CHAT_ID (Variables).
Якщо їх ще немає — чесно пише про це і нічого не ламає.
"""

import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

token = os.environ.get("TELEGRAM_BOT_TOKEN")
chat = os.environ.get("TELEGRAM_CHAT_ID")
if not token or not chat:
    print("Telegram ще не налаштовано (немає TELEGRAM_BOT_TOKEN або TELEGRAM_CHAT_ID) — звіт не надіслано.")
    sys.exit(0)

text = open(sys.argv[1] if len(sys.argv) > 1 else "report.txt", encoding="utf-8").read().strip()
body = urllib.parse.urlencode({"chat_id": chat, "text": text, "disable_web_page_preview": "true"}).encode()
try:
    with urllib.request.urlopen(f"https://api.telegram.org/bot{token}/sendMessage", data=body, timeout=30) as answer:
        json.load(answer)
    print("Звіт надіслано в Telegram:", chat)
except urllib.error.HTTPError as error:
    print(f"ПОМИЛКА від Telegram ({error.code}):", json.load(error).get("description", ""))
    sys.exit(1)
