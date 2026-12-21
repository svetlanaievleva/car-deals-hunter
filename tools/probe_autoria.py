"""
ПРОБНИЙ ЗАПУСК AUTO.RIA: дізнаємося, які поля є в оголошеннях.

Безпека (репозиторій публічний, журнал запуску бачать усі):
- ключ ніколи не друкується (адреси запитів не виводимо);
- імена, телефони, тексти описів продавців НЕ друкуємо — лише назви полів
  і безпечні значення (рік, ціна, пробіг, позначки так/ні).
Робить небагато запитів (до ~10), щоб не витрачати ліміт.
"""
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

BASE = "https://developers.ria.com/auto"
KEY = os.environ.get("AUTO_RIA_API_KEY", "")
PRIVATE = ("phone", "user", "seller", "email", "name", "description", "contact", "link", "photo", "secure")
SAFE_TEXT = ("title", "markname", "modelname", "fuelname", "gearboxname", "regionname", "cityname",
             "subcategoryname", "categorynameeng", "race", "usd", "eur", "uah", "year", "version")


def get(path, **params):
    params["api_key"] = KEY
    url = f"{BASE}{path}?{urllib.parse.urlencode(params, doseq=True)}"
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "car-deals-hunter"}), timeout=60) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        body = e.read()[:300].decode("utf-8", "ignore").replace(KEY, "***") if KEY else ""
        print(f"  ⚠️ {path}: помилка {e.code} {body}")
        return None


def show(obj, prefix="", depth=0):
    """Друкує дерево полів: назва — тип — (безпечне значення)."""
    if depth > 4:
        return
    if isinstance(obj, dict):
        for k, v in obj.items():
            low = k.lower()
            if isinstance(v, (dict, list)):
                print(f"{prefix}{k}: {type(v).__name__}")
                if any(p in low for p in PRIVATE):
                    print(f"{prefix}  (вміст приховано — особисті дані)")
                    continue
                show(v if isinstance(v, dict) else (v[0] if v else {}), prefix + "  ", depth + 1)
            else:
                value = ""
                if any(p in low for p in PRIVATE) and low not in SAFE_TEXT:
                    value = "(приховано)"
                elif isinstance(v, (bool, int, float)) or v is None or low in SAFE_TEXT:
                    value = repr(v)[:60]
                else:
                    value = f"(текст, {len(str(v))} симв.)"
                print(f"{prefix}{k}: {value}")


def find(items, name):
    for it in items or []:
        if str(it.get("name", "")).lower() == name.lower():
            return it.get("value")
    return None


def main():
    if not KEY:
        print("ПОМИЛКА: немає AUTO_RIA_API_KEY у сейфі (Secrets).")
        sys.exit(1)

    print("1) Марки (легкові):")
    marks = get("/categories/1/marks")
    if marks is None:
        print("Ключ не підходить для AUTO.RIA або сервіс не увімкнено в «Моїх дозволах».")
        sys.exit(1)
    ford = find(marks, "Ford")
    print(f"  усього марок: {len(marks)}; Ford = {ford}")

    models = get(f"/categories/1/marks/{ford}/models") if ford else None
    fusion = find(models, "Fusion")
    print(f"2) Модель Ford Fusion = {fusion}")

    states = get("/states")
    kyiv = next((s.get("value") for s in states or [] if "Київ" in str(s.get("name"))), None)
    print(f"3) Регіон Київська = {kyiv}; усього регіонів: {len(states or [])}")

    print("4) Пошук (Ford Fusion, від 2014, до $15000, Київщина):")
    found = get("/search", category_id=1, **{"marka_id[0]": ford, "model_id[0]": fusion,
                "s_yers[0]": 2014, "price_do": 15000, "currency": 1, "state[0]": kyiv, "countpage": 10})
    if found:
        show(found, "  ")
    ids = ((found or {}).get("result", {}).get("search_result", {}) or {}).get("ids", [])

    if ids:
        print(f"5) Одне оголошення (id {ids[0]}) — які поля є:")
        show(get("/info", auto_id=ids[0]) or {}, "  ")

    print("6) Середня ціна (Ford Fusion 2015):")
    avg = get("/average_price", marka_id=ford, model_id=fusion, yers=2015)
    if avg:
        show(avg, "  ")
    print("Готово. Запитів зроблено: близько 6.")


if __name__ == "__main__":
    main()
