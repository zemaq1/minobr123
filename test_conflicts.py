import unittest
from app import run_job, ROOT


class ConflictTests(unittest.TestCase):
    def test_conflicts(self):
        source = (ROOT / "examples/07-conflicts.txt").read_text(encoding="utf-8-sig")
        for short in [True, False]:
            audit = run_job({"source":source, "federal":short, "slideLimit":3})["audit"]
            self.assertEqual(len(audit["conflicts"]),5)
            for group in audit["conflicts"]:
                for row in group["entries"]:
                    self.assertEqual(source[row["start"]:row["end"]],row["number"])
