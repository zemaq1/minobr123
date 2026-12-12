from app import run_job
from core import parse
import unittest

class Regression(unittest.TestCase):
    def test_dates_and_plan(self):
        src = "Итоги года\nРезультаты\n2025. Начало приёма 01.02.2025. Участвуют 120 школ.\n1. Провести оценку."
        data = run_job({"source":src})
        self.assertEqual([r["number"] for r in data["audit"]["rows"]], ["2025","01.02.2025","120","1"])
        self.assertEqual(data["candidates"][-1]["text"],"1. Провести оценку.")
        self.assertEqual(data["slides"][1]["title"],"Результаты")

    def test_conflict(self):
        src = "# Доклад\nСредний балл составил 78,4.\nСредний балл составил 87,4."
        data = run_job({"source":src})
        self.assertTrue(data["warning"])
        self.assertEqual(data["audit"]["possibleConflictsByLine"],[(2,3)])

    def test_long_line(self):
        with self.assertRaisesRegex(ValueError,"Строки 3"):
            parse("# Доклад\nУчаствуют 15 школ.\n" + "образование " * 120)

    def test_volume(self):
        src = "# Доклад\n" + "".join(f"# Раздел {i}\nПоказатель составил {i} баллов.\n" for i in range(50))
        data = run_job({"source":src, "limit":48})
        self.assertLessEqual(len(data["slides"]),15)
        self.assertIn(48, data["selected"])

    def test_conclusions(self):
        data = run_job({"source":"# Отчёт\n# Выводы\nПлан выполнен.\n# Проверка\nОпрошено 300 семей."})
        self.assertEqual(data["slides"][-2]["title"],"Выводы")

if __name__ == "__main__":
    unittest.main()
