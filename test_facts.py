from app import run_job, edit, sign, ROOT
from facts import tokens, check
from presentation import ET,A,P
from base64 import b64decode
from io import BytesIO
from zipfile import ZipFile
from hashlib import sha256
import unittest

SOURCE = (ROOT/"examples/08-facts.txt").read_text("utf8")
def change(deck,cmd):
    deck["signature"]=sign(deck,b"local")
    return edit(dict(deck=deck,command=cmd),b"local")

def demo(short=False):
    d=run_job(dict(source=SOURCE,federal=short,slideLimit=4,selected=[1,2,3,4]))
    for cmd in ("Замени 65 на 56 на слайде 2","Замени Рощина на Лаврова на слайде 2",
                "Замени май на 16 мая на слайде 3"):
        d=change(d,cmd)
    return d

class FactTests(unittest.TestCase):
    def test_both_modes(self):
        for short in (False,True):
            d=demo(short)
            a=d["audit"]
            self.assertEqual(a["normalizedSource"],SOURCE)
            self.assertEqual([f["value"] for f in a["unconfirmed"]],["Лаврова","56","16 мая"])
            self.assertEqual(a["pptxSha256"],sha256(b64decode(d["pptx"])).hexdigest())
            self.assertTrue(all(x["ok"] for x in a["accessibility"]))
            with ZipFile(BytesIO(b64decode(d["pptx"]))) as ppt:
                for i in (2,3):
                    root=ET.fromstring(ppt.read(f"ppt/slides/result{i}.xml"))
                    self.assertIn("Не подтверждено","".join(root.itertext()))
                    self.assertTrue(any(x.get("u")=="sng" for x in root.iter(A+"rPr")))
            for cmd in ("Замени 56 на 65 на слайде 2","Замени Лаврова на Рощина на слайде 2",
                        "Замени 16 мая на май на слайде 3"):
                d=change(d,cmd)
            self.assertEqual(d["audit"]["unconfirmed"],[])
            with ZipFile(BytesIO(b64decode(d["pptx"]))) as ppt:
                self.assertNotIn("Не подтверждено",ppt.read("ppt/slides/result2.xml").decode())

    def test_context_and_repeats(self):
        src="# Отчёт\nВ работе 12 площадок приняли участие 240 педагогов.\nВ работе 204 школ приняли участие 230 педагогов."
        d=run_job(dict(source=src,selected=[1,2]))
        d=change(d,"Замени 240 на 204 на слайде 2")
        self.assertEqual([(x["value"],x["expected"]) for x in d["audit"]["unconfirmed"]],[("204","240")])
        d=run_job(dict(source="# Отчёт\n# Начало\nПрибыли 15 делегаций.\n# Итоги\nПрибыли 15 делегаций.",selected=[1,2]))
        for n in (2,3):
            d=change(d,f"Замени 15 на 17 на слайде {n}")
        self.assertEqual([x["slide"] for x in d["audit"]["unconfirmed"]],[2,3])

    def test_name_and_missing(self):
        d=run_job(dict(source=SOURCE,selected=[1,2,3,4]))
        d=change(d,"Замени Крылова на Крылов на слайде 3")
        self.assertEqual(d["audit"]["unconfirmed"][0]["value"],"Крылов")
        d["slides"][1]["bullets"][1]+=" Представлено 8 районов."
        check(d)
        self.assertEqual(d["audit"]["unconfirmed"][0]["value"],"8")
        self.assertIsNone(d["audit"]["unconfirmed"][0]["expected"])

    def test_visuals(self):
        d=run_job(dict(source=(ROOT/"examples/06-data.txt").read_text("utf-8-sig")))
        for i,old,new in [(2,42,43),(3,84,86)]:
            d=change(d,f"Замени {old} на {new} на слайде {i}")
        self.assertEqual([f["object"] for f in d["audit"]["unconfirmed"]],["chart","table"])

    def test_tokens(self):
        self.assertEqual([m[0] for _,m in tokens("18 апреля 2026 года, 12.03.2026, 12,5%, Сомов и Лаврова")],
                         ["18 апреля 2026 года","12.03.2026","12,5%","Сомов","Лаврова"])

