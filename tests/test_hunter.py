"""
Тести агента — 6 перевірок з ТЗ (розділ 7) + 2 додаткові + 8 для AUTO.RIA і Telegram + 5 для Ревізора + 3 для умов 25.12.
Запуск:  python3 -m unittest discover tests -v
"""

import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import hunter  # noqa: E402

CONFIG = hunter.load_json(hunter.CONFIG, {})
# Для перевірки рівнів ТЗ (👍/🔥/⚠️) — без порогу публікації «тільки найвигідніші».
CONFIG_ALL = dict(CONFIG, публікувати_від_відсотків=0)
KUGA, MEGANE = CONFIG["пошук"]["моделі"]
LISTINGS, PRICES = hunter.source_test()


def find(finds, ad_id):
    return next((f for f in finds if f["id"] == ad_id), None)


class TestHunter(unittest.TestCase):
    def setUp(self):
        self.finds, self.stats = hunter.analyse(LISTINGS, PRICES, CONFIG_ALL, set())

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
        second, stats = hunter.analyse(LISTINGS, PRICES, CONFIG_ALL, seen)
        self.assertEqual(second, [])
        self.assertEqual(stats["повтори"], len(seen))

    def test_7_perekup(self):
        """t7: продавець має 12 оголошень -> відсіяно як перекуп"""
        self.assertIsNone(find(self.finds, "t7"))

    def test_8_malo_danyh(self):
        """t6: ринкова ціна з 4 оголошень -> позначка «ринкова ціна неточна»"""
        notes = " ".join(find(self.finds, "t6")["примітки"])
        self.assertIn("ринкова ціна неточна", notes)

    def test_21_tilky_naivyhidnishi(self):
        """Умова 25.12 «тільки найвигідніші»: 👍 (18%) не публікуємо, але рахуємо; 🔥 і ⚠️ лишаються"""
        finds, stats = hunter.analyse(LISTINGS, PRICES, CONFIG, set())
        self.assertIsNone(find(finds, "t1"))
        goods = sum(1 for f in self.finds if f["рівень"] == "good")
        self.assertEqual(stats["нижче_порогу"], goods)
        self.assertEqual(find(finds, "t2")["рівень"], "top")
        self.assertEqual(find(finds, "t3")["рівень"], "suspicious")
        self.assertIn(f"не публікуємо: {goods}", hunter.make_report(finds, stats, "2026-12-25", "", False))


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
        self.search = KUGA

    def test_9_mitky_ryzyku_i_ssha(self):
        """Позначка «пошкоджене», стан і згадка США потрапляють у мітки"""
        ad = self.autoria.convert(self.info, "Ford Fusion")
        self.assertEqual(ad["пробіг_км"], 120000)
        self.assertTrue(any("пошкоджене" in m for m in ad["мітки"]))
        self.assertTrue(any("США" in m for m in ad["мітки"]))
        self.assertIsNone(self.autoria.fits(ad, self.search))

    def test_10_vidsiv_za_tz(self):
        """Умови 25.12: старий рік, дорожче бюджету, пробіг понад 250 тис., нерозмитнене — відсіюються;
        дизель і механіка тепер підходять (пальне й коробку не обмежуємо)"""
        for field, value, reason in (("year", 2013, "рік"), ("raceInt", 260, "пробіг"),
                                     ("gearboxName", "Ручна / Механіка", None), ("fuelName", "Дизель, 2.0 л.", None)):
            info = json.loads(json.dumps(self.info))
            info["autoData"][field] = value
            self.assertEqual(self.autoria.fits(self.autoria.convert(info, "Ford Kuga"), self.search), reason)
        info = json.loads(json.dumps(self.info), )
        info["USD"] = 12500
        self.assertEqual(self.autoria.fits(self.autoria.convert(info, "Ford Kuga"), self.search), "ціна")
        info = json.loads(json.dumps(self.info))
        info["autoInfoBar"]["custom"] = True
        self.assertEqual(self.autoria.fits(self.autoria.convert(info, "Ford Kuga"), self.search),
                         "не розмитнене / за кордоном")

    def test_23_ne_na_khodu_vidsiv(self):
        """Рішення 25.12: «не на ходу / на запчастини» і «невідремонтовані» — відсіюються; відремонтовані — ні"""
        bad = CONFIG["пошук"]["відсіювати_стан"]
        for title, reason in (("Не на ходу / На запчастини", "не на ходу / невідремонтоване"),
                              ("Невідремонтовані пошкодження", "не на ходу / невідремонтоване"),
                              ("Професійно відремонтовані пошкодження", None)):
            info = json.loads(json.dumps(self.info))
            info["technicalCondition"] = {"id": 3, "title": title}
            self.assertEqual(self.autoria.fits(self.autoria.convert(info, "Ford Kuga"), self.search, bad), reason)

    def test_22_megane_3_pokolinnia(self):
        """Megane 3: 2008–2016 і до 7 000 $ — 2017 рік (вже Megane 4) і 7 500 $ відсіюються"""
        info = json.loads(json.dumps(self.info))
        info["USD"], info["autoData"]["year"] = 6500, 2012
        self.assertIsNone(self.autoria.fits(self.autoria.convert(info, MEGANE["назва"]), MEGANE))
        info["autoData"]["year"] = 2017
        self.assertEqual(self.autoria.fits(self.autoria.convert(info, MEGANE["назва"]), MEGANE), "рік")
        info["autoData"]["year"], info["USD"] = 2012, 7500
        self.assertEqual(self.autoria.fits(self.autoria.convert(info, MEGANE["назва"]), MEGANE), "ціна")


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
        self.memory = {"номери": {"регіон": 10, "Ford Kuga": [24, 2874], MEGANE["назва"]: [62, 586],
                                  "кузови": {"Універсал": 2}}, "ціни": {}}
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
        self.assertIsNone(self.memory["ціни"]["Ford Kuga|2017"]["середня_usd"])

    def test_12_kandydat_ne_hubytsia_pry_limiti(self):
        """Ліміт перед ринковою ціною -> оголошення чекає в «кандидатах», завтра оціниться"""
        self.autoria.Ria = FakeRia(self.sample, limit_on="/average_price")
        checked = {}
        listings, prices, log = self.autoria.fetch(CONFIG, checked, self.memory)
        self.assertTrue(log["ліміт_RIA"])
        self.assertIn("ria-1", self.memory["кандидати"])
        # Наступного дня ціна вже є -> оголошення оцінюється, повторного запиту подробиць немає
        self.memory["ціни"]["Ford Kuga|2017"] = {"середня_usd": 12000, "оголошень": 200,
                                                   "дата": __import__("datetime").date.today().isoformat()}
        self.autoria.Ria = FakeRia(self.sample)
        listings, prices, log = self.autoria.fetch(CONFIG, checked, self.memory)
        self.assertEqual([ad["id"] for ad in listings], ["ria-1"])
        self.assertEqual(self.memory["кандидати"], {})

    def test_20_zalyshok_limitu_ne_propadaie(self):
        """Черга лише в першої моделі -> увесь денний ліміт іде на неї (помилка 24.12: перевірено 11 з 22)"""
        class OneModelQueue(FakeRia):
            def get(self, path, params=None, missing_ok=False):
                if path == "/search":
                    self.requests += 1
                    ids = list(range(1, 41)) if params["model_id[0]"] == 2874 else []
                    return {"result": {"search_result": {"ids": ids, "count": len(ids)}}}
                return super().get(path, params, missing_ok)
        self.autoria.Ria = OneModelQueue(self.sample)
        listings, prices, log = self.autoria.fetch(CONFIG, {}, self.memory)
        self.assertEqual(log["нових_перевірено"], self.autoria.MAX_INFO_PER_RUN)
        self.assertEqual(log["відкладено_на_завтра"], 40 - self.autoria.MAX_INFO_PER_RUN)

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


class TestRevizor(unittest.TestCase):
    """Ревізор: 5 перевірок без запитів до AUTO.RIA."""

    def setUp(self):
        import datetime
        import revizor
        self.r, self.dt = revizor, datetime
        self.today = datetime.date(2026, 12, 25)
        self.morning = datetime.datetime(2026, 12, 25, 5, 50, tzinfo=datetime.timezone.utc)
        self.good = {"id": "ria-1", "модель": "Ford Kuga", "ціна_usd": 7500, "середня_usd": 12065, "знижка_відсотків": 37.8,
                     "рівень": "top"}
        self.runs = [{"дата": "2026-12-24", "час_utc": "05:50", "результат": "успіх", "запитів": 25},
                     {"дата": "2026-12-25", "час_utc": "05:50", "результат": "успіх", "запитів": 25,
                      "знайдено_пошуком": 100, "нових_перевірено": 15, "відкинуто": 3, "черга": 50}]

    def audit(self, runs=None, finds=None, now=None, files=()):
        return self.r.audit(self.runs if runs is None else runs,
                            {"знахідки": [self.good]} if finds is None else finds,
                            CONFIG, self.today, now or self.morning, files)

    def test_15_vse_harazd(self):
        line, problems = self.audit()
        self.assertEqual(problems, [])
        self.assertIn("усе гаразд", line)
        self.assertIn("50/1000", line)

    def test_16_biudzhet(self):
        runs = self.runs + [{"дата": "2026-12-25", "час_utc": "06:00", "результат": "успіх", "запитів": 880}]
        line, problems = self.audit(runs)
        self.assertTrue(any("💰" in p for p in problems))

    def test_17_rozklad(self):
        runs = [{"дата": "2026-12-23", "час_utc": "05:50", "результат": "успіх", "запитів": 1},
                dict(self.runs[1], час_utc="12:48")]  # 24.12 не було, 25.12 запізнився
        line, problems = self.audit(runs)
        self.assertTrue(any("учора" in p for p in problems))
        self.assertTrue(any("запізнився" in p for p in problems))

    def test_18_pererakhunok(self):
        bad = dict(self.good, знижка_відсотків=10.0, рівень="good")
        line, problems = self.audit(finds={"знахідки": [bad]})
        self.assertTrue(any("🧮" in p for p in problems))

    def test_19_osobysti_dani(self):
        import tempfile
        path = os.path.join(tempfile.mkdtemp(), "x.json")
        with open(path, "w", encoding="utf-8") as f:
            f.write('{"опис": "дзвоніть 0671234567"}')
        line, problems = self.audit(finds={"тест": True, "знахідки": [dict(self.good, id="t1")]}, files=[path])
        self.assertEqual(sum("🔒" in p for p in problems), 3)


if __name__ == "__main__":
    unittest.main()
