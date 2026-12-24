"""
Листоноша: надсилає звіт у Telegram — спершу короткий підсумок (report.txt),
потім кожну НОВУ знахідку окремим постом із фото авто, ціною, знижкою і ризиками.

Налаштування:
- TELEGRAM_BOT_TOKEN — пароль бота (сейф Secrets);
- TELEGRAM_CHAT_ID   — канал: щоденний звіт і знахідки (Variables). Можна кілька адрес через кому.
- TELEGRAM_ALERT_CHAT_ID — особистий чат Світлани (Secrets: TELEGRAM_PERSONAL_CHAT_ID):
                       сюди — ЛИШЕ ТРИВОГИ (збій агента або зауваження Ревізора).
                       Усе гаразд — в особистий чат нічого не приходить (рішення Світлани 24.12).

Фото беремо з посилання, яке дає офіційний API AUTO.RIA, і надсилаємо файлом
(так Telegram надійно показує його в стрічці). Немає фото — пост без фото.
Імен і телефонів продавців у постах немає — лише посилання на оголошення.

Якщо налаштувань ще немає — чесно пише про це і нічого не ламає.
"""

import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

HERE = os.path.dirname(os.path.abspath(__file__))
FINDS = os.path.join(HERE, "docs", "finds.json")
MAX_CARDS = 10  # більше — лише на сторінці, щоб не засипати канал


def call(token, method, data, headers=None):
    request = urllib.request.Request(f"https://api.telegram.org/bot{token}/{method}", data=data,
                                     headers=headers or {})
    for attempt in (1, 2, 3):
        try:
            with urllib.request.urlopen(request, timeout=60) as answer:
                return json.load(answer)
        except urllib.error.HTTPError:
            raise
        except OSError as error:  # обрив зв'язку — пробуємо ще раз
            if attempt == 3:
                raise
            print(f"Обрив зв'язку з Telegram ({error}), спроба {attempt + 1} з 3…")
            time.sleep(10 * attempt)


def send_text(token, chat, text):
    body = urllib.parse.urlencode({"chat_id": chat, "text": text,
                                   "link_preview_options": json.dumps({"is_disabled": True})}).encode()
    return call(token, "sendMessage", body)


def download(url):
    request = urllib.request.Request(url, headers={"User-Agent": "car-deals-hunter"})
    with urllib.request.urlopen(request, timeout=60) as answer:
        data = answer.read(10_000_001)
    if len(data) > 10_000_000:
        raise ValueError("фото завелике для Telegram")
    return data


def send_photo(token, chat, photo, caption):
    boundary = uuid.uuid4().hex
    parts = []
    for name, value in (("chat_id", chat), ("caption", caption)):
        parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode())
    parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="photo"; filename="car.jpg"\r\n'
                 f"Content-Type: image/jpeg\r\n\r\n".encode() + photo + b"\r\n")
    parts.append(f"--{boundary}--\r\n".encode())
    return call(token, "sendPhoto", b"".join(parts),
                {"Content-Type": f"multipart/form-data; boundary={boundary}"})


def money(value):
    return f"{value:,}".replace(",", " ") + " $"


def caption(find):
    """Текст поста про одну знахідку (лише факти з AUTO.RIA і розрахунки програми)."""
    lines = [f"{find['позначка']} · {find['модель']} {find['рік']}",
             f"💵 {money(find['ціна_usd'])} — на {find['знижка_відсотків']:g}% дешевше за середню "
             f"({money(find['середня_usd'])})"]
    details = []
    if find.get("пробіг_км") is not None:
        details.append(f"🛣 {find['пробіг_км'] // 1000} тис. км")
    if find.get("місто") and find["місто"] != "немає даних":
        details.append(f"📍 {find['місто']}")
    if details:
        lines.append(" · ".join(details))
    risks = [f"слова в описі: «{word}»" for word in find.get("ризики", [])] + find.get("примітки", [])
    if risks:
        lines.append("")
        lines.append("Зверніть увагу:")
        lines += [f"• {risk}" for risk in risks]
    lines.append("")
    lines.append(f"🔗 Оголошення: {find['посилання']}")
    lines.append("Це не порада купувати — лише факти. Історію авто перевіряйте за VIN.")
    return "\n".join(lines)[:1024]


def main():
    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    chats = [c.strip() for c in os.environ.get("TELEGRAM_CHAT_ID", "").split(",") if c.strip()]
    if not token or not chats:
        print("Telegram ще не налаштовано (немає TELEGRAM_BOT_TOKEN або TELEGRAM_CHAT_ID) — звіт не надіслано.")
        return 0

    text = open(sys.argv[1] if len(sys.argv) > 1 else "report.txt", encoding="utf-8").read().strip()
    data = json.load(open(FINDS, encoding="utf-8")) if os.path.exists(FINDS) else {}
    new = [f for f in data.get("знахідки", []) if f.get("нове_сьогодні")] if not data.get("збій") else []
    order = {"top": 0, "good": 1, "suspicious": 2}
    new.sort(key=lambda f: (order.get(f["рівень"], 3), -f["знижка_відсотків"]))
    if len(new) > MAX_CARDS:
        text += f"\nУ постах нижче — {MAX_CARDS} найкращих; решта ({len(new) - MAX_CARDS}) — на сторінці."

    photos = {}
    for find in new[:MAX_CARDS]:
        if find.get("фото"):
            try:
                photos[find["id"]] = download(find["фото"])
            except Exception as error:
                print(f"Фото для {find['id']} не завантажилось ({error}) — пост буде без фото.")

    failed = 0
    for number, chat in enumerate(chats, start=1):
        try:
            send_text(token, chat, text)
            for find in new[:MAX_CARDS]:
                if find["id"] in photos:
                    try:
                        send_photo(token, chat, photos[find["id"]], caption(find))
                        continue
                    except urllib.error.HTTPError as error:
                        print(f"Telegram не прийняв фото ({error.code}) — надсилаю текстом.")
                send_text(token, chat, caption(find))
            print(f"Адреса {number} з {len(chats)}: звіт і {len(new[:MAX_CARDS])} знахідок надіслано "
                  f"({len(photos)} з фото).")
        except urllib.error.HTTPError as error:
            failed += 1
            print(f"Адреса {number} з {len(chats)}: ПОМИЛКА від Telegram ({error.code}):",
                  json.load(error).get("description", ""))
    alert_chat = os.environ.get("TELEGRAM_ALERT_CHAT_ID", "").strip()
    revizor = data.get("ревізор") or {}
    if alert_chat and (data.get("збій") or revizor.get("гаразд") is False):
        alert = "🚨 Тривога: Мисливець за авто\n\n" + text
        try:
            send_text(token, alert_chat, alert)
            print("Тривогу надіслано в особистий чат.")
        except urllib.error.HTTPError as error:
            failed += 1
            print(f"Тривога: ПОМИЛКА від Telegram ({error.code}):", json.load(error).get("description", ""))
    elif alert_chat:
        print("Усе гаразд — в особистий чат нічого не надсилаю.")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
