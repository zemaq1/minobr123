import unittest
from app import ROOT, run_job
from semantic import NAME
from zipfile import ZipFile
from io import BytesIO
from base64 import b64decode

class LocalTests(unittest.TestCase):
    def test_graphics(self):
        src = (ROOT / "examples/06-data.txt").read_text(encoding="utf-8-sig")
        data = run_job({"source":src, "model":True})
        self.assertEqual(data["mode"], NAME)
        self.assertEqual([s["visual"]["kind"] for s in data["slides"] if s["visual"]],["chart","table","chart"])
        with ZipFile(BytesIO(b64decode(data["pptx"]))) as ppt:
            for i in [2,4]:
                with ZipFile(BytesIO(ppt.read(f"ppt/embeddings/data{i}.xlsx"))) as book:
                    self.assertIsNone(book.testzip())
            self.assertIn(b"<a:tbl>",ppt.read("ppt/slides/result3.xml"))
        for row in data["audit"]["rows"]:
            self.assertEqual(src[row["start"]:row["end"]],row["number"])

    def test_focus(self):
        source = "# Итоги\\nУважаемые коллеги!\\nВ проекте участвуют 120 школ.\\nВ проекте участвуют 120 школ.\\nПредлагаем продлить проект до мая."
        data = run_job({"source":source.replace("\\n","\n"), "model":True,"federal":True,"slideLimit":3})
        self.assertEqual(data["selected"],[2,4])
