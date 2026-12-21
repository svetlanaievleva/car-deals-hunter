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
MAX_INFO_PER_RUN = 60  # подробиць за один запуск (по ~20 на модель); ліміт RIA невідомий, береженося
PAUSE_SECONDS = 3  # пауза між запитами, щоб не перевищувати ліміт RIA


class RateLimited(Exception):
    """RIA каже «забагато запитів» (429)."""
AUTOMATIC = ("автомат", "типтронік", "варіатор", "робот")
USA_WORDS = ("сша", "usa", "америк", "copart", "iaai", "аукціон")


class Ria:
    def __init__(self, key):
        self.key = key
        self.requests = 0

    def get(self, path, params=None):
        params = dict(params or {})
        params["api_key"] = self.key
        url = f"{BASE}{path}?{urllib.parse.urlencode(params, doseq=True)}"
        request = urllib.request.Request(url, headers={"User-Agent": "car-deals-hunter"})
        for attempt in (1, 2):
            time.sleep(PAUSE_SECONDS)
            self.requests += 1
            try:
                with urllib.request.urlopen(request, timeout=60) as answer:
                    return json.load(answer)
            except urllib.error.HTTPError as error:
                if error.code == 429:
                    hints = {k: v for k, v in error.headers.items()
                             if "limit" in k.lower() or "retry" in k.lower()}
                    print(f"RIA: що каже сервер про ліміт: {hints or 'нічого'}")
                    if attempt == 1:
                        print(f"RIA: ліміт запитів (429) після {self.requests} запитів — чекаю 60 с і пробую ще раз")
                        time.sleep(60)
                        continue
                    raise RateLimited("AUTO.RIA: ліміт запитів (429), спробуємо завтра") from None
                # Ключ у тексті помилки не показуємо.
                raise RuntimeError(f"AUTO.RIA відповіла помилкою {error.code} на запит {path}") from None


def find_value(items, name):
    for item in items or []:
        if str(item.get("name", "")).strip().lower() == name.lower():
            return item.get("value")
    return None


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
    return {
        "id": f"ria-{auto.get('autoId') or info.get('autoId')}",
        "модель": model_name,
        "рік": auto.get("year"),
        "ціна_usd": info.get("USD"),
        "пробіг_км": race * 1000 if isinstance(race, int) else None,
        "місто": info.get("locationCityName") or "немає даних",
        "опис": description,  # лише для перевірки слів; на сторінку не потрапляє
        "фото": "",
        "посилання": SITE + "/uk" + link if link.startswith("/") else (link or SITE),
        "продавець": info.get("userId"),
        "дилер": bool((info.get("dealer") or {}).get("id")),
        "коробка": auto.get("gearboxName") or "",
        "пальне": auto.get("fuelName") or "",
        "нерозмитнене": bool(bar.get("custom")),
        "за_кордоном": bool(bar.get("abroad")),
        "продано": bool(auto.get("isSold")),
        "мітки": notes,
    }


def fits(ad, search):
    """Чи підходить оголошення під умови ТЗ. Повертає причину відмови або None."""
    if ad["продано"]:
        return "продано"
    if not ad["рік"] or ad["рік"] < search["рік_від"]:
        return "рік"
    if not ad["ціна_usd"] or ad["ціна_usd"] > search["бюджет_usd"]:
        return "ціна"
    if ad["пробіг_км"] is None or ad["пробіг_км"] > search["пробіг_до_км"]:
        return "пробіг"
    if not any(word in ad["коробка"].lower() for word in AUTOMATIC):
        return "коробка"
    if not ad["пальне"].lower().startswith("бензин"):
        return "пальне"
    if ad["нерозмитнене"] or ad["за_кордоном"]:
        return "не розмитнене / за кордоном"
    return None


def fetch(config, checked):
    """
    Повертає (оголошення, ринкові_ціни, журнал).
    checked — словник уже перевірених id (змінюється на місці).
    """
    key = os.environ.get("AUTO_RIA_API_KEY")
    if not key:
        raise RuntimeError("Ключ AUTO.RIA не знайдено (немає AUTO_RIA_API_KEY у сейфі).")
    ria = Ria(key)
    search = config["пошук"]
    log = {"знайдено_пошуком": 0, "нових_перевірено": 0, "відкинуто": {}, "відкладено_на_завтра": 0,
           "ліміт_RIA": False}

    marks = ria.get("/categories/1/marks")
    states = ria.get("/states")
    region = next((s.get("value") for s in states if "Київ" in str(s.get("name"))), None)
    if region is None:
        raise RuntimeError("Не знайдено регіон «Київська» в AUTO.RIA.")

    listings, prices, budget = [], [], MAX_INFO_PER_RUN
    for full_name in search["моделі"]:
        mark_name, model_name = full_name.split(" ", 1)
        mark = find_value(marks, mark_name)
        models = ria.get(f"/categories/1/marks/{mark}/models") if mark else []
        model = find_value(models, model_name)
        if not mark or not model:
            raise RuntimeError(f"Не знайдено модель {full_name} в AUTO.RIA.")

        ids, page = [], 0
        while True:
            result = ria.get("/search", {
                "category_id": 1, "marka_id[0]": mark, "model_id[0]": model,
                "s_yers[0]": search["рік_від"], "price_do": search["бюджет_usd"], "currency": 1,
                "state[0]": region, "countpage": 100, "page": page,
                "order_by": 2,  # спершу дешевші — саме серед них вигідні
            })
            found = ((result.get("result") or {}).get("search_result") or {})
            batch = found.get("ids") or []
            ids += [str(i) for i in batch]
            page += 1
            if len(batch) < 100 or page >= 10:
                break
        log["знайдено_пошуком"] += len(ids)

        years = set()
        model_budget = MAX_INFO_PER_RUN // len(search["моделі"])
        for auto_id in ids:
            if model_budget <= 0 and auto_id not in checked:
                log["відкладено_на_завтра"] += 1
                continue
            if auto_id in checked:
                continue
            if budget <= 0:
                log["відкладено_на_завтра"] += 1
                continue
            budget -= 1
            model_budget -= 1
            try:
                info = ria.get("/info", {"auto_id": auto_id})
            except RateLimited:
                log["ліміт_RIA"] = True
                budget = 0
                log["відкладено_на_завтра"] += 1
                continue
            ad = convert(info, full_name)
            log["нових_перевірено"] += 1
            reason = fits(ad, search)
            checked[auto_id] = reason or "підходить"
            if reason:
                log["відкинуто"][reason] = log["відкинуто"].get(reason, 0) + 1
                continue
            listings.append(ad)
            years.add(ad["рік"])

        for year in sorted(years):
            try:
                avg = ria.get("/average_price", {"marka_id": mark, "model_id": model, "yers": year})
            except RateLimited:
                log["ліміт_RIA"] = True
                continue
            mean = avg.get("interQuartileMean") or avg.get("arithmeticMean")
            if mean:
                prices.append({"модель": full_name, "рік": year,
                               "середня_usd": round(mean), "оголошень": avg.get("total", 0)})

    # Перекупи: скільки оголошень одного продавця серед знайдених (неповна картина — лише наш пошук).
    per_seller = {}
    for ad in listings:
        if ad["продавець"]:
            per_seller[ad["продавець"]] = per_seller.get(ad["продавець"], 0) + 1
    for ad in listings:
        ad["оголошень_продавця"] = per_seller.get(ad["продавець"], 1)
        if ad["дилер"]:
            ad["мітки"].append("продає автосалон/дилер")

    log["запитів_до_RIA"] = ria.requests
    return listings, prices, log
