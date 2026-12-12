import base64
import io
import unittest
import zipfile
import xml.etree.ElementTree as ET
from app import ROOT, run_job
from core import NUM
from presentation import A

class FederalTest(unittest.TestCase):
    def test_examples(self):
        for path in (ROOT / "examples").glob("*.txt"):
            source = path.read_text(encoding="utf-8-sig")
            result = run_job({"source": source, "federal": True})
            self.assertLessEqual(len(result["slides"]), 10)
            self.assertTrue(result["federal"])
            with zipfile.ZipFile(io.BytesIO(base64.b64decode(result["pptx"]))) as doc:
                for i, slide in enumerate(result["slides"], 1):
                    self.assertLessEqual(len(slide["bullets"]), 2)
                    root = ET.fromstring(doc.read(f"ppt/notesSlides/brief{i}.xml"))
                    notes = [t.text for t in root.iter(A + "t")]
                    self.assertEqual(notes, slide["notes"])
                    for n in NUM.finditer(" ".join(notes)):
                        self.assertIn(n[0],source)

    def test_manual(self):
        source = "# Отчёт\n" + "".join(f"# Блок {i}\nПоказатель составил {i} баллов.\n" for i in range(50))
        result = run_job({"source":source,"federal":True})
        self.assertEqual(len(result["slides"]),10)
        with self.assertRaisesRegex(ValueError, "до 10"):
            run_job({"source":source, "selected":list(range(1,10)), "federal":True})
        result = run_job({"source":source,"selected":list(range(1,9)),"federal":True})
        self.assertEqual(len(result["slides"]),10)

    def test_plain_report(self):
        source = " ".join(f"Показатель составил {i} баллов." for i in range(1,100))
        result = run_job({"source":source,"federal":True})
        self.assertEqual(len(result["slides"]),10)
        self.assertEqual(len(result["selected"]),16)

    def test_slide_limits(self):
        source = (ROOT / "examples/01-ege.txt").read_text(encoding="utf-8-sig")
        for cap in range(3, 11):
            with self.subTest(cap=cap):
                request = {"source": source, "federal": True, "slideLimit": cap}
                data = run_job(request)
                self.assertEqual(len(data["slides"]), cap)
                self.assertEqual(len(data["audit"]["speakerNotes"]), cap)
                self.assertEqual(data["slideLimit"], cap)
                with self.assertRaises(ValueError):
                    run_job({**request, "selected": [c["id"] for c in data["candidates"]]})
        for bad in (2, 11, 5.5, True, None, "5"):
            with self.assertRaises(ValueError):
                run_job({"source": source, "federal": True, "slideLimit": bad})
        small = run_job({"source": "План работ\nЗаявки принимаются до мая.", "federal": True, "slideLimit": 7})
        self.assertEqual(len(small["slides"]), 3)
