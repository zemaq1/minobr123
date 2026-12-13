"""On-device extractive ranking. No network calls, downloads or generated figures."""
from functools import lru_cache
from pathlib import Path
from threading import Lock
import re
import numpy as np
import onnxruntime as ort
from tokenizers import Tokenizer
from core import NUM, relevance

ROOT = Path(__file__).parent / "model"
LOCK = Lock()
NAME = "MiniLM · локально"


class ModelLoadError(Exception):
    pass


@lru_cache(maxsize=1)
def load_model():
    ort.disable_telemetry_events()
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = 2
    opts.inter_op_num_threads = 1
    opts.enable_cpu_mem_arena = False
    try:
        session = ort.InferenceSession(str(ROOT / "model.onnx"), opts, providers=["CPUExecutionProvider"])
        tokenizer = Tokenizer.from_file(str(ROOT / "tokenizer.json"))
    except Exception as exc:
        # Native ONNX and tokenizer bindings use different exception families.
        raise ModelLoadError("Не удалось открыть файлы MiniLM.") from exc
    tokenizer.enable_truncation(max_length=128)
    tokenizer.enable_padding(pad_id=1, pad_token="<pad>")
    return session, tokenizer


def encode(texts):
    vectors = []
    with LOCK:
        session, tokenizer = load_model()
        for start in range(0, len(texts), 8):
            batch = tokenizer.encode_batch(texts[start:start + 8])
            ids = np.asarray([item.ids for item in batch], dtype=np.int64)
            mask = np.asarray([item.attention_mask for item in batch], dtype=np.int64)
            hidden = session.run(None, {"input_ids": ids, "attention_mask": mask,
                                        "token_type_ids": np.zeros_like(ids)})[0]
            pooled = (hidden * mask[:, :, None]).sum(axis=1) / mask.sum(axis=1)[:, None]
            vectors.append(pooled / np.maximum(np.linalg.norm(pooled, axis=1, keepdims=True), 1e-8))
    return np.vstack(vectors)


def rank(title, items):
    anchors = [title.text, "Основные итоги, охват участников и достигнутые результаты",
               "Трудности, нерешённые вопросы и риски", "Решения, сроки и дальнейшие действия"]
    matrix = encode(anchors + [item.quote.text for item in items])
    vectors = matrix[len(anchors):]
    similarities = vectors @ vectors.T
    topic = vectors @ matrix[:len(anchors)].T
    lexical = relevance(items)
    scores = {}
    seen = set()
    for i, item in enumerate(items):
        text = item.quote.text.casefold()
        key = (item.heading.text.casefold(), text.strip(" .!?"))
        if key in seen:
            continue
        seen.add(key)
        facts = bool(NUM.search(text))
        decision = bool(re.search(r"итог|результат|решени|вывод|требуется|проблем|риск|предлага|необходим|следующ", item.heading.text.casefold() + " " + text))
        filler = bool(re.search(r"^(уважаем|здравствуй|добрый день|спасибо за|рад приветствовать|разрешите)", text))
        scores[i] = (1.3 * topic[i, 0] + 1.6 * topic[i, 1:].max() + similarities[i].mean()
                     + lexical[item.id] + .65 * facts + .55 * decision - 3 * filler - .4 * item.full_slide())
    # Diversify the shortlist and penalize paraphrases of already selected sentences.
    ordered = []
    covered = set()
    redundancy = np.zeros(len(items))
    while scores:
        best = max(scores, key=lambda i: scores[i] - .8 * redundancy[i]
                   + .6 * (items[i].heading not in covered))
        score = scores.pop(best)
        if score < 0 and ordered:
            continue
        ordered.append(items[best].id)
        covered.add(items[best].heading)
        redundancy = np.maximum(redundancy, similarities[best])
    return ordered
