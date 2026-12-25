"""
ПРОБА НОВИХ МОДЕЛЕЙ (25.12.2026, ≈20 запитів): Ford Kuga з 2014 до $12 000
і Renault Megane 3 універсал з 2008 до $7 000, Київська обл.
Друкує лише номери і кількості (жодних особистих даних).
"""
import json
import os
import urllib.parse
import urllib.request

KEY = os.environ["AUTO_RIA_API_KEY"]


def get(path, **params):
    url = "https://developers.ria.com/auto" + path + "?" + urllib.parse.urlencode(dict(params, api_key=KEY))
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "car-deals-hunter"}), timeout=60) as r:
            return json.load(r)
    except Exception as error:
        return {"помилка": getattr(error, "code", str(error))}


def value(items, name):
    for item in items if isinstance(items, list) else []:
        if str(item.get("name", "")).lower() == name.lower():
            return item.get("value")
    return None


marks = get("/categories/1/marks")
ford, renault = value(marks, "Ford"), value(marks, "Renault")
kuga = value(get(f"/categories/1/marks/{ford}/models"), "Kuga")
megane = value(get(f"/categories/1/marks/{renault}/models"), "Megane")
bodies = get("/categories/1/bodystyles")
print("Ford", ford, "Kuga", kuga, "| Renault", renault, "Megane", megane)
print("Кузови:", [(b.get("name"), b.get("value")) for b in bodies] if isinstance(bodies, list) else bodies)
wagon = value(bodies, "Універсал")


def count(label, **extra):
    data = get("/search", category_id=1, currency=1, **{"state[0]": 10, "countpage": 10}, **extra)
    print(f"{label:45} → {((data.get('result') or {}).get('search_result') or {}).get('count', data)}")


K = {"marka_id[0]": ford, "model_id[0]": kuga, "s_yers[0]": 2014, "price_do": 12000}
count("Kuga 2014+ ≤12k", **K)
count("Kuga + бензин", **K, **{"type[0]": 1})
count("Kuga + автомат", **K, **{"gearbox[0]": 2, "gearbox[1]": 3, "gearbox[2]": 4, "gearbox[3]": 5})
count("Kuga + пробіг ≤150", **K, raceTo=150)
count("Kuga + бензин+автомат+≤150", **K, raceTo=150, **{"type[0]": 1, "gearbox[0]": 2, "gearbox[1]": 3, "gearbox[2]": 4, "gearbox[3]": 5})

M = {"marka_id[0]": renault, "model_id[0]": megane, "s_yers[0]": 2008, "po_yers[0]": 2016, "price_do": 7000}
count("Megane 2008–2016 ≤7k (усі кузови)", **M)
count("Megane + універсал", **M, **{"body_id[0]": wagon})
count("Megane універсал + бензин", **M, **{"body_id[0]": wagon, "type[0]": 1})
count("Megane універсал + автомат", **M, **{"body_id[0]": wagon, "gearbox[0]": 2, "gearbox[1]": 3, "gearbox[2]": 4, "gearbox[3]": 5})
count("Megane універсал + пробіг ≤250", **M, raceTo=250, **{"body_id[0]": wagon})

for label, params in [("Kuga 2016", {"marka_id": ford, "model_id": kuga, "yers": 2016}),
                      ("Megane 2012 (усі)", {"marka_id": renault, "model_id": megane, "yers": 2012}),
                      ("Megane 2012 універсал", {"marka_id": renault, "model_id": megane, "yers": 2012, "body_id": wagon})]:
    avg = get("/average_price", **params)
    print(f"Середня {label:25} → {avg.get('interQuartileMean')} (оголошень {avg.get('total')})" if "помилка" not in avg else f"Середня {label} → {avg}")
