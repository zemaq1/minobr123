import unittest
from unittest.mock import patch
from pathlib import Path
from tempfile import TemporaryDirectory
from app import run_job, semantic, ROOT
from facts import tokens, check
from test_facts import change, SOURCE


class Review(unittest.TestCase):
    def test_geography_and_titles(self):
        text = "Директор Иванов И.И. представил школы Свердловской области. Выступил ПЕТРОВ."
        self.assertEqual([m[0] for k,m in tokens(text) if k=="Фамилия"],["Иванов","ПЕТРОВ"])

    def test_measurements(self):
        text = "На 01.05 выделено 1.5 млн рублей, рост 2.75%."
        self.assertEqual([(k,m[0]) for k,m in tokens(text)],
                         [("Дата","01.05"),("Число","1.5"),("Число","2.75%")])

    def test_new_value_before_existing(self):
        d = run_job(dict(source=SOURCE, selected=[1,2]))
        d["slides"][1]["bullets"][0] = "На площадке 7 " + d["slides"][1]["bullets"][0]
        check(d)
        self.assertEqual([f["value"] for f in d["audit"]["unconfirmed"]],["7"])

    def test_bad_commands(self):
        d = run_job(dict(source=SOURCE,selected=[1,2]))
        for cmd in ("Убери число на слайде 2","Сократи слайд 2 и 3","Сделай слайд 2","Замени 65 на 65 на слайде 2"):
            with self.assertRaises(ValueError):
                change(d,cmd)
        self.assertEqual(len(d["slides"][1]["bullets"]),2)
        d=change(d,"На слайде 2 удали пункт 1")
        self.assertEqual(len(d["slides"][1]["bullets"]),1)
        self.assertIn("65",d["slides"][1]["bullets"][0])

    def test_model_fallback(self):
        with TemporaryDirectory() as folder, patch.object(semantic,"ROOT",Path(folder)):
            semantic.load_model.cache_clear()
            d=run_job(dict(source=SOURCE,model=True))
            self.assertIn("резервный",d["warning"])
            self.assertTrue(d["pptx"])

    def test_all_examples(self):
        for example in ROOT.glob("examples/*.txt"):
            with self.subTest(example=example):
                d = run_job(dict(source=example.read_text("utf-8-sig"),model=True))
                self.assertEqual(d["mode"],semantic.NAME)
                self.assertFalse(d["audit"]["unconfirmed"])
                self.assertTrue(all(s["notes"] for s in d["slides"]))
                self.assertEqual(d["seconds"],sum(s["seconds"] for s in d["slides"]))
                self.assertTrue(all(row["ok"] for row in d["audit"]["accessibility"]))
                for f in d["audit"]["facts"]:
                    self.assertEqual(d["audit"]["normalizedSource"][f["start"]:f["end"]],f["value"])
