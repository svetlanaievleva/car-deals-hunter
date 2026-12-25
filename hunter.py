"""
АГЕНТ «Мисливець за вигідними авто» — версія 1 (без AI).

Що робить простими словами:
1. Бере оголошення з AUTO.RIA (або ТЕСТОВІ з ключем --test).
2. Відкидає вже показані (без дублів).
3. Відкидає перекупів і шахраїв: стоп-слова і продавці з багатьма оголошеннями.
4. Порівнює ціну з середньою ринковою -> рахує знижку -> рівень 👍 🔥 ⚠️.
5. Позначає ризики за словами в описі ("після ДТП", "під ремонт"...).
6. Зберігає знахідки для сторінки (docs/finds.json) і текст звіту для Telegram.

Усі цифри рахує ця програма, а не AI.

Запуск:
    python3 hunter.py --test     # на тестових оголошеннях
    python3 hunter.py            # на справжніх даних AUTO.RIA
"""

import argparse
import datetime
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
CONFIG = os.path.join(HERE, "config.json")
TEST_DATA = os.path.join(HERE, "data", "test_listings.json")
SEEN = os.path.join(HERE, "data", "seen.json")
CHECKED = os.path.join(HERE, "data", "checked.json")
RIA_MEMORY = os.path.join(HERE, "data", "ria_memory.json")
FINDS = os.path.join(HERE, "docs", "finds.json")
REPORT = os.path.join(HERE, "report.txt")
RUNS = os.path.join(HERE, "data", "runs.json")  # журнал запусків для Ревізора
SKIP_FLAG = os.path.join(HERE, "skip.flag")  # «сьогодні вже відпрацював» -> Telegram не надсилає

LEVELS = {"good": "👍 Вигідно", "top": "🔥 ТОП-вигода", "suspicious": "⚠️ Підозріло"}


def load_json(path, default):
    if not os.path.exists(path):
        return default
    with open(path, encoding="utf-8") as file:
        return json.load(file)


def save_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as file:
        json.dump(data, file, ensure_ascii=False, indent=2)


# ---------- Джерела даних ----------

def source_test():
    """Тестові оголошення і тестові ринкові ціни."""
    data = load_json(TEST_DATA, {})
    return data["оголошення"], data["ринкові_ціни"]


def source_autoria(config):
    """Справжні дані AUTO.RIA (див. autoria.py). Запам'ятовує перевірені оголошення."""
    import autoria
    checked = load_json(CHECKED, {})
    memory = load_json(RIA_MEMORY, {})
    try:
        listings, prices, log = autoria.fetch(config, checked, memory)
    finally:
        save_json(CHECKED, checked)  # зберігаємо перевірене навіть при збої
        save_json(RIA_MEMORY, memory)
    print("Журнал AUTO.RIA:", json.dumps(log, ensure_ascii=False))
    return listings, prices, log


# ---------- Логіка агента ----------

def contains_any(text, words):
    text = text.lower()
    return [word for word in words if word in text]


def market_price(prices, model, year):
    for item in prices:
        if item["модель"] == model and item["рік"] == year:
            return item
    return None


def analyse(listings, prices, config, seen_ids):
    """Повертає (знахідки, статистика). Нічого не вигадує."""
    levels = config["рівні"]
    finds = []
    stats = {"перевірено": 0, "повтори": 0, "стоп_слова": 0, "перекупи": 0,
             "без_ринкової_ціни": 0, "звичайна_ціна": 0}

    for ad in listings:
        stats["перевірено"] += 1

        if ad["id"] in seen_ids:
            stats["повтори"] += 1
            continue

        if contains_any(ad.get("опис", ""), config["стоп_слова"]):
            stats["стоп_слова"] += 1
            continue

        seller_ads = ad.get("оголошень_продавця")
        if seller_ads is not None and seller_ads > config["максимум_оголошень_одного_продавця"]:
            stats["перекупи"] += 1
            continue

        market = market_price(prices, ad["модель"], ad["рік"])
        if market is None:
            stats["без_ринкової_ціни"] += 1
            continue

        discount = round((market["середня_usd"] - ad["ціна_usd"]) / market["середня_usd"] * 100, 1)
        if discount >= levels["підозріло_від"]:
            level = "suspicious"
        elif discount >= levels["топ_від"]:
            level = "top"
        elif discount >= levels["вигідно_від"]:
            level = "good"
        else:
            stats["звичайна_ціна"] += 1
            continue
        # «Тільки найвигідніші»: нижче порогу публікації — лише рахуємо у звіті.
        if discount < config.get("публікувати_від_відсотків", 0):
            stats["нижче_порогу"] = stats.get("нижче_порогу", 0) + 1
            continue

        risks = contains_any(ad.get("опис", ""), config["слова_ризику"])
        notes = []
        if level == "top":
            notes.append("перевірити ризики")
        if level == "suspicious":
            notes.append("ціна підозріло низька — можливі приховані пошкодження або шахрайство")
        notes += ad.get("мітки", [])
        if market["оголошень"] < config["мінімум_оголошень_для_середньої"]:
            notes.append(f"ринкова ціна неточна: мало даних ({market['оголошень']} оголошень)")

        finds.append({
            "id": ad["id"],
            "модель": ad["модель"],
            "рік": ad["рік"],
            "ціна_usd": ad["ціна_usd"],
            "середня_usd": market["середня_usd"],
            "знижка_відсотків": discount,
            "рівень": level,
            "позначка": LEVELS[level],
            "пробіг_км": ad.get("пробіг_км"),
            "місто": ad.get("місто", "немає даних"),
            "фото": ad.get("фото", ""),
            "посилання": ad["посилання"],
            "ризики": risks,
            "примітки": notes,
        })

    stats["поріг"] = config.get("публікувати_від_відсотків", 0)
    return finds, stats


def make_report(finds, stats, today, page_url, test_mode, log=None):
    count = {level: sum(1 for f in finds if f["рівень"] == level) for level in LEVELS}
    lines = []
    if test_mode:
        lines.append("🧪 ТЕСТОВИЙ ЗАПУСК (вигадані оголошення, не AUTO.RIA)")
    lines.append(f"🚗 Мисливець за авто — {today}")
    if log:
        lines.append(f"🔎 На AUTO.RIA за вашими умовами: {log['знайдено_пошуком']} оголошень")
        rejected = sum(log["відкинуто"].values())
        lines.append(f"🧐 Сьогодні детально перевірено нових: {log['нових_перевірено']}"
                     + (f" (не підійшли за ТЗ: {rejected})" if rejected else ""))
    lines.append(f"Оцінено за ринковою ціною: {stats['перевірено']}")
    lines.append(f"Знайдено: 👍 {count['good']}  🔥 {count['top']}  ⚠️ {count['suspicious']}")
    if stats.get("нижче_порогу"):
        lines.append(f"Вигідні, але не найвигідніші (знижка менше {stats.get('поріг', 25)}%) — не публікуємо: {stats['нижче_порогу']}")
    lines.append(f"Відсіяно: стоп-слова {stats['стоп_слова']}, перекупи {stats['перекупи']}, повтори {stats['повтори']}")
    if log:
        if log.get("без_ринкової_ціни"):
            lines.append(f"Без ринкової ціни (AUTO.RIA не має даних): {log['без_ринкової_ціни']}")
        waiting = log.get("відкладено_на_завтра", 0) + log.get("чекають_оцінки", 0)
        if log.get("ліміт_RIA"):
            lines.append("⏳ Частину моделей не встигли переглянути через ліміт — черга продовжиться завтра.")
        elif waiting:
            lines.append(f"⏳ Чекають наступних днів (ліміт безкоштовного тарифу): {waiting}")
        if log.get("ліміт_RIA"):
            lines.append("ℹ️ Досягнуто годинного ліміту AUTO.RIA — це нормально, решту агент перевірить завтра.")
        for problem in log.get("помилки", []):
            lines.append(f"⚠️ Частковий збій: {problem}")
    if page_url:
        lines.append(f"Сторінка: {page_url}")
    return "\n".join(lines)


def record_run(result, log=None):
    """Дописує запуск у журнал data/runs.json (для Ревізора). Без особистих даних — лише числа."""
    import autoria
    now = datetime.datetime.now(datetime.timezone.utc)
    entry = {"дата": now.date().isoformat(), "час_utc": now.strftime("%H:%M"), "результат": result,
             "запитів": autoria.REQUESTS_MADE}
    if log:
        entry.update({"знайдено_пошуком": log.get("знайдено_пошуком", 0),
                      "нових_перевірено": log.get("нових_перевірено", 0),
                      "відкинуто": sum(log.get("відкинуто", {}).values()),
                      "черга": log.get("відкладено_на_завтра", 0) + log.get("чекають_оцінки", 0)})
        if log.get("ліміт_RIA"):  # ліміт обірвав пошук — розмір черги невідомий, не вводимо Ревізора в оману
            entry.pop("черга")
    runs = load_json(RUNS, [])
    runs.append(entry)
    save_json(RUNS, runs[-400:])


def already_done_today(today):
    """Чи був сьогодні вже успішний запуск (щоб запасний запуск не витрачав ліміт удруге)."""
    data = load_json(FINDS, {})
    return data.get("дата") == today and not data.get("збій") and not data.get("тест")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--test", action="store_true", help="тестові оголошення")
    args = parser.parse_args()

    config = load_json(CONFIG, {})
    today = datetime.date.today().isoformat()
    page_url = os.environ.get("PAGE_URL", "")

    if not args.test and os.environ.get("SKIP_IF_DONE") == "1" and already_done_today(today):
        print("Сьогодні агент уже успішно відпрацював — повторний запуск пропущено (ліміт не витрачено).")
        open(SKIP_FLAG, "w").close()
        record_run("пропущено")
        return

    try:
        if args.test:
            listings, prices = source_test()
            log = None
        else:
            listings, prices, log = source_autoria(config)
    except Exception as error:
        message = f"⚠️ Мисливець за авто — {today}\nЗБІЙ: {error}\nНових знахідок сьогодні немає. Попередні знахідки на сторінці збережено."
        # Попередні справжні знахідки НЕ стираємо — лише показуємо плашку про збій.
        old = [f for f in load_json(FINDS, {}).get("знахідки", []) if str(f.get("id", "")).startswith("ria-")]
        for find in old:
            find["нове_сьогодні"] = False
        save_json(FINDS, {"дата": today, "тест": args.test, "збій": str(error), "знахідки": old})
        with open(REPORT, "w", encoding="utf-8") as file:
            file.write(message)
        print(message)
        if not args.test:
            record_run("збій")
        sys.exit(1)

    # У тестовому режимі не запам'ятовуємо показане, щоб тест можна було повторювати.
    seen = [] if args.test else load_json(SEEN, [])
    finds, stats = analyse(listings, prices, config, set(seen))

    old = load_json(FINDS, {}).get("знахідки", []) if not args.test else []
    # Старі знахідки — лише справжні (id AUTO.RIA «ria-…»), тестові ніколи не змішуємо зі справжніми.
    old = [f for f in old if str(f.get("id", "")).startswith("ria-")]
    # Після зміни умов пошуку (25.12) знахідки старих моделей зі сторінки прибираємо.
    current = {m["назва"] for m in config["пошук"]["моделі"]}
    old = [f for f in old if f.get("модель") in current]
    # Рішення 25.12: прибрати зі сторінки авто «не на ходу / на запчастини / невідремонтовані».
    bad = config["пошук"].get("відсіювати_стан", [])
    old = [f for f in old if not any(w in " ".join(f.get("примітки", [])).lower() for w in bad)]
    for find in finds:
        find["нове_сьогодні"] = True
        find["дата"] = today
    for find in old:
        find["нове_сьогодні"] = False

    save_json(FINDS, {"дата": today, "тест": args.test, "збій": None,
                      "статистика": stats, "знахідки": finds + old})
    if not args.test:
        save_json(SEEN, seen + [find["id"] for find in finds])
        record_run("успіх", log)

    report = make_report(finds, stats, today, page_url, args.test, log)
    with open(REPORT, "w", encoding="utf-8") as file:
        file.write(report)
    print(report)


if __name__ == "__main__":
    main()
