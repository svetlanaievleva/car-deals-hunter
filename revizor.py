"""
РЕВІЗОР агента «Мисливець за вигідними авто».

Що робить простими словами: щоранку після Мисливця перевіряє його роботу —
сам НЕ робить жодного запиту до AUTO.RIA (не витрачає ліміт) і не використовує AI.

5 перевірок:
1. 💰 Бюджет AUTO.RIA: скільки запитів витрачено за 30 днів (ліміт 1000) і чи вистачить.
2. ⏰ Розклад: чи був запуск учора, чи не запізнився сьогоднішній.
3. 🧮 Розрахунки: знижки й рівні перераховано вдруге, незалежно від Мисливця.
4. 🔒 Безпека публічних файлів: немає телефонів, e-mail, імен продавців і тестових авто.
5. 📉 Мовчазні поломки: 0 оголошень у пошуку; усі відкинуто; черга не зменшується 3 дні.

Результат — рядок «🕵️ Ревізор: …» у кінці звіту для Telegram і на сторінці.
Ревізор нічого не виправляє сам — лише чесно повідомляє.
"""

import datetime
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
CONFIG = os.path.join(HERE, "config.json")
FINDS = os.path.join(HERE, "docs", "finds.json")
RUNS = os.path.join(HERE, "data", "runs.json")  # журнал запусків (пише Мисливець)
REPORT = os.path.join(HERE, "report.txt")

MONTH_LIMIT = 1000   # безкоштовний тариф AUTO.RIA: 1000 запитів на 30 днів
LATE_AFTER_UTC = 7   # запуск пізніше 07:00 UTC (09:00 за Києвом) вважаємо запізненням
PUBLIC_FILES = [os.path.join(HERE, "docs", "finds.json"), os.path.join(HERE, "data", "seen.json"),
                os.path.join(HERE, "data", "checked.json"), RUNS]
PHONE = re.compile(r"(?<!\d)(?:\+?38)?0\d{9}(?!\d)")
EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")
PRIVATE_KEYS = ("телефон", "phone", "email", "ім'я", "імя", "name_seller", "userName", "контакт")


def load(path, default):
    if not os.path.exists(path):
        return default
    with open(path, encoding="utf-8") as file:
        return json.load(file)


def check_budget(runs, today):
    since = today - datetime.timedelta(days=29)
    used = sum(r.get("запитів", 0) for r in runs if datetime.date.fromisoformat(r["дата"]) >= since)
    week = sum(r.get("запитів", 0) for r in runs
               if datetime.date.fromisoformat(r["дата"]) > today - datetime.timedelta(days=7))
    text = f"бюджет AUTO.RIA за 30 днів: {used}/{MONTH_LIMIT}"
    problems = []
    if used >= MONTH_LIMIT * 0.9:
        problems.append(f"💰 витрачено {used} з {MONTH_LIMIT} запитів за 30 днів — ліміт майже вичерпано")
    elif week / 7 * 30 > MONTH_LIMIT:
        problems.append(f"💰 темп {round(week / 7)} запитів/день — за 30 днів вийде понад {MONTH_LIMIT}")
    return text, problems


def check_schedule(runs, today, now_utc):
    """Час — у UTC (Київ взимку = UTC+2, влітку = UTC+3)."""
    problems = []
    days = {r["дата"] for r in runs if r.get("результат") != "пропущено"}
    yesterday = (today - datetime.timedelta(days=1)).isoformat()
    first_ever = min((r["дата"] for r in runs), default=today.isoformat())
    if yesterday not in days and yesterday >= first_ever:
        problems.append("⏰ учора запуску не було")
    # Запізнення рахуємо лише для ПЕРШОГО запуску дня (разові дозапуски вдень — це нормально).
    first = min((r["час_utc"] for r in runs if r["дата"] == today.isoformat() and r.get("час_utc")),
                default=now_utc.strftime("%H:%M"))
    if int(first[:2]) >= LATE_AFTER_UTC:
        problems.append(f"⏰ перший запуск сьогодні запізнився (о {first} UTC)")
    return problems


def check_math(finds, config):
    levels = config["рівні"]
    problems = []
    for f in finds.get("знахідки", []):
        if not f.get("середня_usd") or not f.get("ціна_usd"):
            problems.append(f"🧮 {f.get('id')}: немає ціни або середньої")
            continue
        discount = round((f["середня_usd"] - f["ціна_usd"]) / f["середня_usd"] * 100, 1)
        level = ("suspicious" if discount >= levels["підозріло_від"] else
                 "top" if discount >= levels["топ_від"] else
                 "good" if discount >= levels["вигідно_від"] else None)
        if abs(discount - f["знижка_відсотків"]) > 0.1 or level != f["рівень"]:
            problems.append(f"🧮 {f['id']}: знижка/рівень не збігаються з перерахунком ({discount}%)")
        elif f.get("нове_сьогодні") and discount < config.get("публікувати_від_відсотків", 0):
            problems.append(f"🧮 {f['id']}: знижка {discount}% нижче порогу публікації")
    models = {m["назва"] for m in config.get("пошук", {}).get("моделі", [])}
    stale = [f["id"] for f in finds.get("знахідки", []) if models and f.get("модель") not in models]
    if stale:
        problems.append(f"🧮 на сторінці знахідки моделей, яких немає в умовах пошуку: {len(stale)}")
    bad = config.get("пошук", {}).get("відсіювати_стан", [])
    broken = [f["id"] for f in finds.get("знахідки", [])
              if bad and any(w in " ".join(f.get("примітки", [])).lower() for w in bad)]
    if broken:
        problems.append(f"🧮 на сторінці авто «не на ходу / невідремонтовані», хоча їх відсіюємо: {len(broken)}")
    return problems


def check_privacy(finds, files):
    problems = []
    if finds.get("тест"):
        problems.append("🔒 на публічній сторінці тестовий режим")
    fake = [f["id"] for f in finds.get("знахідки", []) if not str(f.get("id", "")).startswith("ria-")]
    if fake:
        problems.append(f"🔒 на сторінці не справжні оголошення: {', '.join(map(str, fake[:5]))}")
    for path in files:
        if not os.path.exists(path):
            continue
        text = open(path, encoding="utf-8").read()
        # Номери оголошень AUTO.RIA — 8 цифр, на телефон (10 цифр з 0) не схожі.
        if PHONE.search(text) or EMAIL.search(text) or any(f'"{key}"' in text for key in PRIVATE_KEYS):
            problems.append(f"🔒 у {os.path.relpath(path, HERE)} схоже на особисті дані — перевірити!")
    return problems


def check_silent(runs):
    problems = []
    real = [r for r in runs if r.get("результат") not in ("пропущено", None)]
    if not real:
        return problems
    last = real[-1]
    if last.get("знайдено_пошуком") == 0 and last.get("результат") == "успіх":
        problems.append("📉 пошук не знайшов жодного оголошення — можливо, змінились фільтри AUTO.RIA")
    if last.get("нових_перевірено", 0) >= 5 and last.get("відкинуто", 0) == last.get("нових_перевірено"):
        problems.append("📉 усі нові оголошення відкинуто — перевірити, чи не зламався відсів")
    by_day = {}
    for r in real:
        if "черга" in r:  # лише запуски, де черга відома
            by_day[r["дата"]] = r["черга"]
    queue = [by_day[d] for d in sorted(by_day)][-4:]
    if len(queue) == 4 and queue[-1] > 0 and queue[-1] >= queue[0]:
        problems.append(f"📉 черга не зменшується 3 дні ({queue[0]} → {queue[-1]})")
    return problems


def audit(runs, finds, config, today, now_utc, files=PUBLIC_FILES):
    budget_text, problems = check_budget(runs, today)
    problems += check_schedule(runs, today, now_utc)
    problems += check_math(finds, config)
    problems += check_privacy(finds, files)
    problems += check_silent(runs)
    if not problems:
        return f"🕵️ Ревізор: усе гаразд · {budget_text}", problems
    return "\n".join([f"🕵️ Ревізор: ⚠️ знайдено {len(problems)} · {budget_text}"]
                     + [f"   {p}" for p in problems]), problems


def main():
    now_utc = datetime.datetime.now(datetime.timezone.utc)
    today = now_utc.date()
    line, problems = audit(load(RUNS, []), load(FINDS, {}), load(CONFIG, {}), today, now_utc)
    print(line)
    if os.path.exists(REPORT):
        with open(REPORT, "a", encoding="utf-8") as file:
            file.write("\n" + line)
    finds = load(FINDS, None)
    if finds is not None:
        finds["ревізор"] = {"дата": today.isoformat(), "гаразд": not problems, "текст": line}
        with open(FINDS, "w", encoding="utf-8") as file:
            json.dump(finds, file, ensure_ascii=False, indent=2)
    return 0  # Ревізор лише повідомляє — робота робота не падає через нього


if __name__ == "__main__":
    sys.exit(main())
