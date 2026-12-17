"""
Помічник: дізнатися номер (chat_id) вашого особистого чату з ботом.

Як працює:
1. Ви відкриваєте бота в Telegram і натискаєте «Start» (або пишете йому будь-що).
2. Цей помічник питає Telegram: «хто нещодавно писав боту?»
3. Кожному, хто писав в особистий чат, бот відповідає: «Ваш chat_id: ...»

Номер НЕ друкується в журналі робота, бо журнали публічного репозиторію бачать усі.
Його бачите тільки ви — у чаті з ботом.
"""

import json
import os
import sys
import urllib.parse
import urllib.request

token = os.environ.get("TELEGRAM_BOT_TOKEN")
if not token:
    print("ПОМИЛКА: немає TELEGRAM_BOT_TOKEN у сейфі (Secrets) цього репозиторію.")
    sys.exit(1)

api = f"https://api.telegram.org/bot{token}/"
with urllib.request.urlopen(api + "getUpdates", timeout=30) as answer:
    updates = json.load(answer).get("result", [])

private = {}
for update in updates:
    message = update.get("message") or {}
    chat = message.get("chat") or {}
    if chat.get("type") == "private":
        private[chat["id"]] = True

if not private:
    print("Не знайдено жодного особистого чату. Відкрийте бота в Telegram, натисніть Start, напишіть «привіт» і запустіть мене ще раз.")
    sys.exit(1)

for chat_id in private:
    text = (f"Ваш chat_id: {chat_id}\n\n"
            "Додайте його в GitHub → Settings → Таємниці та змінні → Дії → Змінні → "
            "TELEGRAM_CHAT_ID (через кому після адреси каналу).")
    body = urllib.parse.urlencode({"chat_id": chat_id, "text": text}).encode()
    urllib.request.urlopen(api + "sendMessage", data=body, timeout=30).close()

print(f"Готово: бот написав номер у {len(private)} особист(ий/і) чат(и). Перевірте Telegram.")
