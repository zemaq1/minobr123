import unittest
from unittest.mock import patch
import base64, zipfile, io, socket
from app import ROOT, run_job, sign, edit


class LocalFlow(unittest.TestCase):
    def test_local(self):
        with self.assertRaises(PermissionError), socket.socket() as sock:
            sock.connect(("192.0.2.1",443))
        with patch.object(socket.socket,"connect",side_effect=AssertionError("network")):
            data = run_job({"model":True,"source":(ROOT/"examples/06-data.txt").read_text(encoding="utf-8-sig")})
        self.assertIn("MiniLM",data["mode"])
        self.assertTrue(all(x["ok"] for x in data["audit"]["accessibility"]))
        token=b"test-only"
        for n,command in [(3,"Сделай слайд 3 короче"),(2,"Замени 42 на 43 на слайде 2"),(5,"Убери пункт 1 на слайде 5")]:
            data["signature"]=sign(data,token)
            with zipfile.ZipFile(io.BytesIO(base64.b64decode(data["pptx"]))) as old:
                data=edit({"deck":data,"command":command,"confirmSource":True},token)
                with zipfile.ZipFile(io.BytesIO(base64.b64decode(data["pptx"]))) as new:
                    diff={k for k in old.namelist() if old.read(k)!=new.read(k)}
                    self.assertTrue(diff)
                    self.assertTrue(diff <= {f"ppt/slides/result{n}.xml",f"ppt/notesSlides/brief{n}.xml",
                                            f"ppt/embeddings/data{n}.xlsx",f"ppt/charts/metrics{n}.xml"})
        self.assertEqual(data["slides"][1]["visual"]["rows"][0]["value"],43)
        self.assertTrue(all(s["notes"] for s in data["slides"]))
