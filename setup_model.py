from pathlib import Path
import hashlib, urllib.request, shutil

base = "https://huggingface.co/Xenova/paraphrase-multilingual-MiniLM-L12-v2/resolve/2c4055b12046f11709e9df2c122e59ffbdc2f900/"
files = [
    ("onnx/model_quantized.onnx","model.onnx","66fc00f5f29afcaff34092e1bdd20008ca3918265a82fb9695a551e510cc4ebc"),
    ("tokenizer.json","tokenizer.json","b60b6b43406a48bf3638526314f3d232d97058bc93472ff2de930d43686fa441")
]
def digest(p):
    with p.open("rb") as f:
        return hashlib.file_digest(f,"sha256").hexdigest()

if __name__=="__main__":
    for remote,name,expected in files:
        target = Path(__file__).parent/"model"/name
        target.parent.mkdir(exist_ok=True)
        if target.is_file() and digest(target)==expected:
            continue
        part=target.with_suffix(".part")
        print("Downloading",name,flush=True)
        with urllib.request.urlopen(base+remote,timeout=100) as response, part.open("wb") as stream:
            shutil.copyfileobj(response,stream)
        if digest(part)!=expected:
            raise ValueError("SHA-256 mismatch: "+name)
        part.replace(target)
    print("MiniLM verified")
