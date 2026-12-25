"""
ДЖЕРЕЛО ДАНИХ: AUTO.RIA (офіційний API developers.ria.com).

Що робить простими словами:
1. Знаходить номери марок/моделей і регіону (Ford Fusion, Toyota Camry, Hyundai Sonata; Київська).
2. Шукає оголошення: від потрібного року, до бюджету, Київщина.
3. Для КОЖНОГО НОВОГО оголошення бере подробиці (рік, ціна, пробіг, коробка, пальне,
   позначки «пошкоджене», «нерозмитнене» тощо) і відсіює те, що не підходить за ТЗ.
4. Бере середню ринкову ціну для моделі й року.
5. Повертає оголошення у звичному для агента форматі.

Безпека: ключ не друкується; імена й телефони продавців не зберігаються —
лише номер продавця (для підрахунку перекупів) і посилання на оголошення.

Ліміт запитів: уже перевірені оголошення запам'ятовуються (data/checked.json)
і повторно не запитуються; за один запуск — не більше MAX_INFO_PER_RUN подробиць.
"""

import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request

BASE = "https://developers.ria.com/auto"
SITE = "https://auto.ria.com"
# Подробиць за запуск. Звичайно 15 (≈25 запитів разом із пошуком і цінами — вкладаємось у 1000/міс).
# Для разового розбору черги робот може передати MAX_INFO (не більше 25: годинний ліміт — 30).
MAX_INFO_PER_RUN = min(25, int(os.environ.get("MAX_INFO") or 15))
REQUESTS_MADE = 0  # скільки запитів до RIA зроблено за цей запуск (для Ревізора, навіть при збої)
PAUSE_SECONDS = int(os.environ.get("RIA_PAUSE", "3"))  # пауза між запитами, щоб не перевищувати ліміт RIA


class RateLimited(Exception):
    """RIA каже «забагато запитів» (429)."""
AUTOMATIC = ("автомат", "типтронік", "варіатор", "робот")
USA_WORDS = ("сша", "usa", "америк", "copart", "iaai", "аукціон")


class Ria:
    def __init__(self, key):
        self.key = key
        self.requests = 0

    def get(self, path, params=None, missing_ok=False):
        """missing_ok=True: відповідь 404 означає «немає даних» -> повертаємо None, без аварії."""
        params = dict(params or {})
        params["api_key"] = self.key
        url = f"{BASE}{path}?{urllib.parse.urlencode(params, doseq=True)}"
        request = urllib.request.Request(url, headers={"User-Agent": "car-deals-hunter"})
        for attempt in (1,):
            time.sleep(PAUSE_SECONDS)
            self.requests += 1
            global REQUESTS_MADE
            REQUESTS_MADE += 1
            try:
                with urllib.request.urlopen(request, timeout=60) as answer:
                    return json.load(answer)
            except urllib.error.HTTPError as error:
                if error.code == 429:
                    hints = {k: v for k, v in error.headers.items()
                             if "limit" in k.lower() or "retry" in k.lower()}
                    print(f"RIA: що каже сервер про ліміт: {hints or 'нічого'}")
                    print(f"RIA: ліміт запитів (429) після {self.requests} запитів — зупиняюсь, решта завтра")
                    raise RateLimited("AUTO.RIA: ліміт запитів (429), спробуємо завтра") from None
                if error.code == 404 and missing_ok:
                    print(f"RIA: {path} — немає даних (404), пропускаю")
                    return None
                # Ключ у тексті помилки не показуємо.
                raise RuntimeError(f"AUTO.RIA відповіла помилкою {error.code} на запит {path}") from None


def find_value(items, name):
    for item in items or []:
        if str(item.get("name", "")).strip().lower() == name.lower():
            return item.get("value")
    return None


def find_photo(info):
    """Посилання на головне фото з даних API (поле photoData). Немає — порожньо."""
    data = info.get("photoData") or {}
    for key in ("seoLinkF", "seoLinkB", "seoLinkM", "seoLinkSX"):
        url = data.get(key)
        if isinstance(url, str) and url.startswith("http"):
            return url
    return ""


def convert(info, model_name):
    """Перекладає подробиці оголошення AUTO.RIA у формат агента. Без імен і телефонів."""
    auto = info.get("autoData") or {}
    bar = info.get("autoInfoBar") or {}
    condition = info.get("technicalCondition") or {}
    description = auto.get("description") or ""
    race = auto.get("raceInt")

    notes = []
    if bar.get("damage"):
        notes.append("AUTO.RIA: позначено як пошкоджене")
    if condition.get("title") and condition.get("id") not in (None, 1):
        notes.append(f"стан за продавцем: {condition['title']}")
    if any(word in description.lower() for word in USA_WORDS):
        notes.append("🇺🇸 в описі згадано США — перевірте самі")

    link = info.get("linkToView") or ""
    photo = find_photo(info)
    return {
        "id": f"ria-{auto.get('autoId') or info.get('autoId')}",
        "модель": model_name,
        "рік": auto.get("year"),
        "ціна_usd": info.get("USD"),
        "пробіг_км": race * 1000 if isinstance(race, int) else None,
        "місто": info.get("locationCityName") or "немає даних",
        "опис": description,  # лише для перевірки слів; на сторінку не потрапляє
        "фото": photo,
        "посилання": SITE + "/uk" + link if link.startswith("/") else (link or SITE),
        "продавець": info.get("userId"),
        "дилер": bool((info.get("dealer") or {}).get("id")),
        "коробка": auto.get("gearboxName") or "",
        "пальне": auto.get("fuelName") or "",
        "нерозмитнене": bool(bar.get("custom")),
        "за_кордоном": bool(bar.get("abroad")),
        "продано": bool(auto.get("isSold")),
        "мітки": notes,
        "стан": condition.get("title") or "",
    }


def bad_condition(text, words):
    """Стан, який Світлана вирішила не показувати (25.12): не на ходу, на запчастини, невідремонтовані пошкодження."""
    return any(word in (text or "").lower() for word in words)


def fits(ad, model, bad_words=()):
    """Чи підходить оголошення під умови моделі з config.json. Повертає причину відмови або None."""
    if ad["продано"]:
        return "продано"
    if not ad["рік"] or ad["рік"] < model["рік_від"] or ad["рік"] > model.get("рік_до", 9999):
        return "рік"
    if not ad["ціна_usd"] or ad["ціна_usd"] > model["бюджет_usd"]:
        return "ціна"
    if model.get("пробіг_до_км") and (ad["пробіг_км"] is None or ad["пробіг_км"] > model["пробіг_до_км"]):
        return "пробіг"
    if model.get("коробка") == "автомат" and not any(word in ad["коробка"].lower() for word in AUTOMATIC):
        return "коробка"
    if model.get("пальне") and not ad["пальне"].lower().startswith(model["пальне"]):
        return "пальне"
    if ad["нерозмитнене"] or ad["за_кордоном"]:
        return "не розмитнене / за кордоном"
    if bad_condition(ad.get("стан"), bad_words):
        return "не на ходу / невідремонтоване"
    return None


def fetch(config, checked, memory):
    """
    Повертає (оголошення, ринкові_ціни, журнал).
    checked — словник уже перевірених id (змінюється на місці).
    memory  — пам'ять агента (змінюється на місці):
      «номери»     — номери марок/моделей/регіону (щоб не питати щодня);
      «ціни»       — ринкові ціни, пам'ятаються 7 днів;
      «кандидати»  — оголошення, що підійшли за ТЗ, але ще не оцінені (немає ринкової ціни
                     або вичерпано ліміт). Вони НЕ губляться: їх оцінять наступного запуску.
    Ліміт RIA (безкоштовний тариф): 30 запитів/год, 1000 на 30 днів.
    Тому: на модель — 1 пошук з фільтрами; подробиць — до MAX_INFO_PER_RUN на всі моделі разом.
    Збій однієї моделі не зупиняє інші; ліміт — повертає те, що встигла, без аварії.
    """
    import datetime
    key = os.environ.get("AUTO_RIA_API_KEY")
    if not key:
        raise RuntimeError("Ключ AUTO.RIA не знайдено (немає AUTO_RIA_API_KEY у сейфі).")
    ria = Ria(key)
    search = config["пошук"]
    today = datetime.date.today()
    log = {"знайдено_пошуком": 0, "нових_перевірено": 0, "відкинуто": {}, "відкладено_на_завтра": 0,
           "ліміт_RIA": False, "помилки": [], "без_фото": 0}
    ids_memory = memory.setdefault("номери", {})
    price_memory = memory.setdefault("ціни", {})
    candidates = memory.setdefault("кандидати", {})

    by_name = {m["назва"]: m for m in search["моделі"]}

    def price_for(full_name, year):
        """Ринкова ціна з пам'яті (до 7 днів) або з AUTO.RIA. Немає даних -> None.
        Для моделі з кузовом (Megane універсал) — середня саме для цього кузова."""
        key_price = f"{full_name}|{year}"
        saved = price_memory.get(key_price)
        if saved and (today - datetime.date.fromisoformat(saved["дата"])).days < 7:
            return saved
        mark, model = ids_memory[full_name]
        params = {"marka_id": mark, "model_id": model, "yers": year}
        if by_name.get(full_name, {}).get("кузов"):
            params["body_id"] = body_id(by_name[full_name]["кузов"])
        avg = ria.get("/average_price", params, missing_ok=True)
        mean = (avg or {}).get("interQuartileMean") or (avg or {}).get("arithmeticMean")
        if not mean:
            # Запам'ятовуємо «немає даних» на 7 днів, щоб не витрачати запити щодня.
            price_memory[key_price] = {"середня_usd": None, "оголошень": 0, "дата": today.isoformat()}
            return None
        saved = {"середня_usd": round(mean), "оголошень": avg.get("total", 0), "дата": today.isoformat()}
        price_memory[key_price] = saved
        return saved

    def body_id(name):
        """Номер кузова AUTO.RIA (Універсал = 2 за пробою 25.12), пам'ятається."""
        bodies = ids_memory.setdefault("кузови", {})
        if name not in bodies:
            bodies[name] = find_value(ria.get("/categories/1/bodystyles"), name)
            if bodies[name] is None:
                raise RuntimeError(f"не знайдено кузов «{name}» в AUTO.RIA")
        return bodies[name]

    waiting = {}  # модель → номери з пошуку
    try:
        if "регіон" not in ids_memory:
            states = ria.get("/states")
            ids_memory["регіон"] = next((s.get("value") for s in states if "Київ" in str(s.get("name"))), None)
        region = ids_memory["регіон"]
        if region is None:
            raise RuntimeError("Не знайдено регіон «Київська» в AUTO.RIA.")

        def check_ids(full_name, ids, budget):
            """Перевіряє до budget нових оголошень моделі. Повертає, скільки запитів витрачено."""
            spent = 0
            for auto_id in ids:
                if auto_id in checked:
                    continue
                if spent >= budget:
                    break
                spent += 1
                info = ria.get("/info", {"auto_id": auto_id}, missing_ok=True)
                if info is None:  # оголошення вже зняли
                    checked[auto_id] = "зняте"
                    continue
                if "photoData" not in info:
                    log["без_фото"] += 1
                ad = convert(info, full_name)
                log["нових_перевірено"] += 1
                reason = fits(ad, by_name[full_name], search.get("відсіювати_стан", ()))
                checked[auto_id] = reason or "підходить"
                if reason:
                    log["відкинуто"][reason] = log["відкинуто"].get(reason, 0) + 1
                    continue
                candidates[ad["id"]] = ad  # не загубиться, навіть якщо далі буде збій
            return spent

        left = MAX_INFO_PER_RUN
        for number, model_cfg in enumerate(search["моделі"]):
            full_name = model_cfg["назва"]
            # Невикористаний бюджет попередньої моделі переходить до наступних.
            per_model = left // (len(search["моделі"]) - number)
            try:
                if full_name not in ids_memory:
                    mark_name, model_name = model_cfg["марка"], model_cfg["модель"]
                    if "марки" not in memory:
                        memory["марки"] = ria.get("/categories/1/marks")
                    mark = find_value(memory["марки"], mark_name)
                    models = ria.get(f"/categories/1/marks/{mark}/models") if mark else []
                    model = find_value(models, model_name)
                    if not mark or not model:
                        raise RuntimeError(f"не знайдено модель {full_name} в AUTO.RIA")
                    ids_memory[full_name] = [mark, model]
                mark, model = ids_memory[full_name]

                params = {
                    "category_id": 1, "marka_id[0]": mark, "model_id[0]": model,
                    "s_yers[0]": model_cfg["рік_від"], "price_do": model_cfg["бюджет_usd"], "currency": 1,
                    "state[0]": region, "countpage": 100, "order_by": 2,  # спершу дешевші
                }
                # Фільтри перевірено пробами 23.12 і 25.12.2026; остаточну перевірку все одно робить fits().
                if model_cfg.get("рік_до"):
                    params["po_yers[0]"] = model_cfg["рік_до"]
                if model_cfg.get("пробіг_до_км"):
                    params["raceTo"] = model_cfg["пробіг_до_км"] // 1000   # тис. км
                if model_cfg.get("кузов"):
                    params["body_id[0]"] = body_id(model_cfg["кузов"])
                if model_cfg.get("пальне") == "бензин":
                    params["type[0]"] = 1
                if model_cfg.get("коробка") == "автомат":  # 2 = автомат (перевірено); 3–5 — інші автоматичні
                    params.update({"gearbox[0]": 2, "gearbox[1]": 3, "gearbox[2]": 4, "gearbox[3]": 5})
                result = ria.get("/search", params)
                found = ((result or {}).get("result") or {}).get("search_result") or {}
                ids = [str(i) for i in found.get("ids") or []]
                log["знайдено_пошуком"] += found.get("count") or len(ids)

                waiting[full_name] = ids
                left -= check_ids(full_name, ids, per_model)
            except RateLimited:
                raise
            except Exception as error:  # збій однієї моделі — пишемо і йдемо далі
                log["помилки"].append(f"{full_name}: {error}")

        # Добір: якщо в одних моделей черга скінчилась, залишок бюджету йде іншим
        # (раніше він переходив лише до наступних моделей, а не до попередніх).
        for full_name, ids in waiting.items():
            if left <= 0:
                break
            try:
                left -= check_ids(full_name, ids, left)
            except RateLimited:
                raise
            except Exception as error:
                log["помилки"].append(f"{full_name} (добір): {error}")

        # Ринкові ціни для всіх кандидатів (і сьогоднішніх, і відкладених раніше).
        # Кандидати старих моделей (до зміни умов) і з відсіяним станом більше не цікаві.
        for ad_id in [i for i, ad in candidates.items() if ad["модель"] not in by_name
                      or bad_condition(ad.get("стан"), search.get("відсіювати_стан", ()))]:
            del candidates[ad_id]
        for model_year in sorted({(ad["модель"], ad["рік"]) for ad in candidates.values()}):
            price_for(*model_year)
    except RateLimited:
        log["ліміт_RIA"] = True

    # Черга на завтра: усе знайдене пошуком, що ще не перевірено.
    log["відкладено_на_завтра"] = sum(1 for ids in waiting.values() for i in ids if i not in checked)

    # Оцінюємо кандидатів, для яких уже є ринкова ціна; решта чекає наступного запуску.
    listings, prices, have = [], [], set()
    for ad_id, ad in list(candidates.items()):
        saved = price_memory.get(f"{ad['модель']}|{ad['рік']}")
        if not saved:
            continue
        del candidates[ad_id]
        if not saved["середня_usd"]:  # AUTO.RIA не має ринкової ціни — чесно рахуємо окремо
            log["без_ринкової_ціни"] = log.get("без_ринкової_ціни", 0) + 1
            continue
        listings.append(ad)
        if (ad["модель"], ad["рік"]) not in have:
            have.add((ad["модель"], ad["рік"]))
            prices.append({"модель": ad["модель"], "рік": ad["рік"],
                           "середня_usd": saved["середня_usd"], "оголошень": saved["оголошень"]})
    log["чекають_оцінки"] = len(candidates)

    # Перекупи: скільки оголошень одного продавця серед знайдених (неповна картина — лише наш пошук).
    per_seller = {}
    for ad in listings:
        if ad["продавець"]:
            per_seller[ad["продавець"]] = per_seller.get(ad["продавець"], 0) + 1
    for ad in listings:
        ad["оголошень_продавця"] = per_seller.get(ad["продавець"], 1)
        if ad["дилер"] and "продає автосалон/дилер" not in ad["мітки"]:
            ad["мітки"].append("продає автосалон/дилер")

    log["запитів_до_RIA"] = ria.requests
    return listings, prices, log
