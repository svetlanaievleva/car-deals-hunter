"""
Тести агента — 6 перевірок з ТЗ (розділ 7) + 2 додаткові + 6 для AUTO.RIA і Telegram.
Запуск:  python3 -m unittest discover tests -v
"""

import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import hunter  # noqa: E402

CONFIG = hunter.load_json(hunter.CONFIG, {})
LISTINGS, PRICES = hunter.source_test()


def find(finds, ad_id):
    return next((f for f in finds if f["id"] == ad_id), None)


class TestHunter(unittest.TestCase):
    def setUp(self):
        self.finds, self.stats = hunter.analyse(LISTINGS, PRICES, CONFIG, set())

    def test_1_vyhidno_15_25(self):
        """t1: на 18% дешевше -> 👍 Вигідно"""
        self.assertEqual(find(self.finds, "t1")["рівень"], "good")

    def test_2_top_25_40_z_ryzykom(self):
        """t2: на 30% дешевше -> 🔥 ТОП + «перевірити ризики» + ризик «дтп»"""
        f = find(self.finds, "t2")
        self.assertEqual(f["рівень"], "top")
        self.assertIn("перевірити ризики", f["примітки"])
        self.assertIn("дтп", f["ризики"])

    def test_3_pidozrilo_ponad_40(self):
        """t3: на 48% дешевше -> ⚠️ Підозріло"""
        self.assertEqual(find(self.finds, "t3")["рівень"], "suspicious")

    def test_4_nyzhche_porogu_ne_pokazuiemo(self):
        """t4: лише на 7% дешевше -> не показуємо"""
        self.assertIsNone(find(self.finds, "t4"))

    def test_5_stop_slovo(self):
        """t5: «передоплата» -> відсіяно"""
        self.assertIsNone(find(self.finds, "t5"))
        self.assertEqual(self.stats["стоп_слова"], 1)

    def test_6_povtor_ne_pokazuiemo(self):
        """Друге коло: вже показане оголошення не повторюється"""
        seen = {f["id"] for f in self.finds}
        second, stats = hunter.analyse(LISTINGS, PRICES, CONFIG, seen)
        self.assertEqual(second, [])
        self.assertEqual(stats["повтори"], len(seen))

    def test_7_perekup(self):
        """t7: продавець має 12 оголошень -> відсіяно як перекуп"""
        self.assertIsNone(find(self.finds, "t7"))

    def test_8_malo_danyh(self):
        """t6: ринкова ціна з 4 оголошень -> позначка «ринкова ціна неточна»"""
        notes = " ".join(find(self.finds, "t6")["примітки"])
        self.assertIn("ринкова ціна неточна", notes)


class TestAutoRia(unittest.TestCase):
    """Перевірка перекладу оголошення AUTO.RIA (на вигаданому прикладі, без мережі)."""

    def setUp(self):
        import autoria
        self.autoria = autoria
        self.info = {
            "USD": 9100, "linkToView": "/auto_ford_fusion_1.html", "userId": 5, "dealer": {"id": 0},
            "autoData": {"autoId": 1, "year": 2017, "raceInt": 120, "gearboxName": "Автомат",
                         "fuelName": "Бензин, 1.5 л.", "isSold": False, "description": "Авто з США"},
            "autoInfoBar": {"damage": True, "custom": False, "abroad": False},
            "technicalCondition": {"id": 2, "title": "Професійно відремонтовані пошкодження"},
        }
        self.search = CONFIG["пошук"]

    def test_9_mitky_ryzyku_i_ssha(self):
        """Позначка «пошкоджене», стан і згадка США потрапляють у мітки"""
        ad = self.autoria.convert(self.info, "Ford Fusion")
        self.assertEqual(ad["пробіг_км"], 120000)
        self.assertTrue(any("пошкоджене" in m for m in ad["мітки"]))
        self.assertTrue(any("США" in m for m in ad["мітки"]))
        self.assertIsNone(self.autoria.fits(ad, self.search))

    def test_10_vidsiv_za_tz(self):
        """Механіка, дизель, нерозмитнене, великий пробіг — відсіюються"""
        for field, value, reason in (("gearboxName", "Ручна / Механіка", "коробка"),
                                     ("fuelName", "Дизель, 2.0 л.", "пальне"),
                                     ("raceInt", 200, "пробіг")):
            info = json.loads(json.dumps(self.info))
            info["autoData"][field] = value
            self.assertEqual(self.autoria.fits(self.autoria.convert(info, "Ford Fusion"), self.search), reason)
        info = json.loads(json.dumps(self.info))
        info["autoInfoBar"]["custom"] = True
        self.assertEqual(self.autoria.fits(self.autoria.convert(info, "Ford Fusion"), self.search),
                         "не розмитнене / за кордоном")


class FakeRia:
    """Підробна AUTO.RIA без мережі: 1 оголошення; ринкової ціни для 2017 року немає (404)."""

    def __init__(self, info, limit_on=None):
        self.info, self.limit_on, self.requests = info, limit_on, 0

    def __call__(self, key):
        return self

    def get(self, path, params=None, missing_ok=False):
        import autoria
        self.requests += 1
        if path == self.limit_on:
            raise autoria.RateLimited("ліміт")
        if path == "/search":
            return {"result": {"search_result": {"ids": [1], "count": 1}}}
        if path == "/info":
            return self.info
        if path == "/average_price":
            return None  # як 404 «немає даних»
        raise AssertionError(path)


class TestReliability(unittest.TestCase):
    """Збої 21–24.12: агент не має падати і не має губити оголошення."""

    def setUp(self):
        import autoria
        self.autoria = autoria
        sample = TestAutoRia()
        sample.setUp()
        self.sample = sample.info
        self.memory = {"номери": {"регіон": 10, "Ford Fusion": [24, 241], "Toyota Camry": [79, 698],
                                  "Hyundai Sonata": [29, 295]}, "ціни": {}}
        os.environ["AUTO_RIA_API_KEY"] = "test"
        self.saved_ria, self.saved_pause = autoria.Ria, autoria.PAUSE_SECONDS

    def tearDown(self):
        self.autoria.Ria = self.saved_ria

    def test_11_nemaie_rynkovoi_ciny_ne_zbiy(self):
        """404 на середню ціну (збій 24.12) -> без аварії, «немає даних» запам'ятовано"""
        self.autoria.Ria = FakeRia(self.sample)
        listings, prices, log = self.autoria.fetch(CONFIG, {}, self.memory)
        self.assertEqual(listings, [])
        self.assertEqual(log["без_ринкової_ціни"], 1)
        self.assertIsNone(self.memory["ціни"]["Ford Fusion|2017"]["середня_usd"])

    def test_12_kandydat_ne_hubytsia_pry_limiti(self):
        """Ліміт перед ринковою ціною -> оголошення чекає в «кандидатах», завтра оціниться"""
        self.autoria.Ria = FakeRia(self.sample, limit_on="/average_price")
        checked = {}
        listings, prices, log = self.autoria.fetch(CONFIG, checked, self.memory)
        self.assertTrue(log["ліміт_RIA"])
        self.assertIn("ria-1", self.memory["кандидати"])
        # Наступного дня ціна вже є -> оголошення оцінюється, повторного запиту подробиць немає
        self.memory["ціни"]["Ford Fusion|2017"] = {"середня_usd": 12000, "оголошень": 200,
                                                   "дата": __import__("datetime").date.today().isoformat()}
        self.autoria.Ria = FakeRia(self.sample)
        listings, prices, log = self.autoria.fetch(CONFIG, checked, self.memory)
        self.assertEqual([ad["id"] for ad in listings], ["ria-1"])
        self.assertEqual(self.memory["кандидати"], {})

    def test_13_dopys_telegram(self):
        """Пост про знахідку: ціна, знижка, ризики, посилання, без імен і телефонів"""
        import send_telegram
        find = {"позначка": "🔥 ТОП-вигода", "модель": "Ford Fusion", "рік": 2017, "ціна_usd": 7500,
                "середня_usd": 12065, "знижка_відсотків": 37.8, "пробіг_км": 122000, "місто": "Київ",
                "ризики": ["дтп"], "примітки": ["AUTO.RIA: позначено як пошкоджене"],
                "посилання": "https://auto.ria.com/uk/x.html"}
        text = send_telegram.caption(find)
        for part in ("7 500 $", "37.8%", "12 065 $", "122 тис. км", "«дтп»", "пошкоджене", "auto.ria.com"):
            self.assertIn(part, text)
        self.assertLessEqual(len(text), 1024)

    def test_14_foto_z_api(self):
        """Фото береться з photoData; немає — порожньо"""
        info = dict(self.sample, photoData={"seoLinkM": "https://cdn.riastatic.com/x.jpg"})
        self.assertEqual(self.autoria.convert(info, "Ford Fusion")["фото"], "https://cdn.riastatic.com/x.jpg")
        self.assertEqual(self.autoria.convert(self.sample, "Ford Fusion")["фото"], "")


if __name__ == "__main__":
    unittest.main()
