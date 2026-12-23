"""
ПРОБА ФІЛЬТРІВ ПОШУКУ AUTO.RIA (≈6 запитів).
Мета: з'ясувати, чи можна відсіяти великий пробіг, механіку й дизель ще на етапі пошуку,
щоб не витрачати дорогі запити подробиць. Порівнюємо кількість знайдених оголошень
без фільтра і з кожним фільтром: якщо число зменшилося — фільтр працює.
Друкує лише числа (жодних особистих даних).
"""
import json
import os
import urllib.parse
import urllib.request

KEY = os.environ["AUTO_RIA_API_KEY"]
BASE = {"category_id": 1, "marka_id[0]": 24, "model_id[0]": 241, "s_yers[0]": 2014,
        "price_do": 15000, "currency": 1, "state[0]": 10, "countpage": 10}
VARIANTS = {
    "без фільтра": {},
    "raceTo=150": {"raceTo": 150},
    "race_do=150": {"race_do": 150},
    "gearbox[0]=2 (автомат)": {"gearbox[0]": 2},
    "type[0]=1 (бензин)": {"type[0]": 1},
    "fuel_id[0]=1": {"fuel_id[0]": 1},
}
for name, extra in VARIANTS.items():
    params = dict(BASE, **extra, api_key=KEY)
    url = "https://developers.ria.com/auto/search?" + urllib.parse.urlencode(params)
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "car-deals-hunter"}), timeout=60) as r:
            data = json.load(r)
        count = ((data.get("result") or {}).get("search_result") or {}).get("count")
        print(f"{name:28} → знайдено {count}")
    except Exception as error:
        print(f"{name:28} → помилка {getattr(error, 'code', '')}")
