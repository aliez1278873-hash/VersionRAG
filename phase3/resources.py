"""No downloads. Read-only model paths; experiments may write only new numbered directories."""

from pathlib import Path
from functools import cache
import os, time, hashlib, json, re
from vr.corpus import read, save, digest

ROOT = Path(__file__).resolve().parents[1]
EXTERNAL = Path(
    os.environ.get("VR_RECALL_MODELS", ROOT / "models" / "extras")
).resolve()
WEIGHTS = {
    "q3": (
        EXTERNAL / "qwen.gguf",
        "061b54daade076b5d3362dac252678d17da8c68f07560be70818cace6590cb1a",
    ),
    "mini": (
        EXTERNAL / "minilm/model_quint8_avx2.onnx",
        "98a01d88b7de996cdea58c32ca71208c09968d143798814b2ea09d3439dc334f",
    ),
    "tokenizer": (
        EXTERNAL / "minilm/tokenizer.json",
        "2c3387be76557bd40970cec13153b3bbf80407865484b209e655e5e4729076b8",
    ),
}
for a in read("assets.json"):
    if a["name"].endswith(".gguf"):
        WEIGHTS["bge" if "bge" in a["name"] else "q2"] = (ROOT / "models" / a["name"], a["sha256"])


@cache
def weight(key):
    path, h = WEIGHTS[key]
    with path.open("rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != h:
            raise ValueError(path)
    return str(path)


def new_run(name):
    if not re.fullmatch(r"[0-9]{3,}-[A-Za-z0-9_-]+", name):
        raise ValueError("use an unused run ID, e.g. 101-dev")
    run = ROOT / "runs" / name
    run.mkdir(exist_ok=False)
    return run


def locked():
    for p, h in read("acceptance/lock.json").items():
        if digest(Path(p).read_bytes()) != h:
            raise ValueError(p)


def dump(f, x):
    print(json.dumps(x, ensure_ascii=False, allow_nan=False), file=f, flush=True)


@cache
def llm(name):
    from llama_cpp import Llama

    return Llama(
        model_path=weight(name),
        n_ctx=4096,
        n_threads=6,
        n_threads_batch=8,
        n_batch=512,
        n_gpu_layers=0,
        verbose=False,
        seed=42,
    )


def tokens(text):
    return len(llm("q3").tokenize(text.encode(), add_bos=False))
