"""
Тести агента — 6 перевірок з ТЗ (розділ 7) + 2 додаткові.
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


if __name__ == "__main__":
    unittest.main()
