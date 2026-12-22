"""Local file resolution only. No model outputs or search results are mocked."""

from functools import cache
import gzip
import hashlib
import json
import os
import shutil
import zipfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent
CACHE = ROOT / ".cache"
MODELS = ROOT / "models"
BASELINE = ROOT / "raglite-1.1.1"
COMMIT = "6a540e1bd10f80093316deb44e049c1308e9f7e7"
RANKER = "ms-marco-MiniLM-L-12-v2"
EMBED = "CompendiumLabs/bge-small-en-v1.5-gguf/bge-small-en-v1.5-q8_0.gguf"
CHAT = "Qwen/Qwen2.5-0.5B-Instruct-GGUF/qwen2.5-0.5b-instruct-q4_k_m.gguf"


def verify(path, digest):
    with path.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != digest:
            raise ValueError(f"Invalid SHA256: {path}")


def check_source():
    archive = ROOT / "raglite-v1.1.1.zip"
    verify(archive, "68875be38341adfaeb14a000d91651598893e768a8b733a06b3cfda505639627")
    with zipfile.ZipFile(archive) as source:
        if source.comment.decode() != COMMIT:
            raise ValueError("Wrong source revision")
        for member in source.namelist():
            if not member.endswith("/") and (ROOT / member).read_bytes() != source.read(member):
                raise ValueError(f"Modified baseline file: {member}")


def prepare():
    check_source()
    for item in json.loads((ROOT / "assets.json").read_text(encoding="utf8")):
        path = MODELS / item["name"]
        verify(path, item["sha256"])
        if path.suffix == ".tiktoken":
            target = CACHE / "tiktoken" / hashlib.sha1(item["url"].encode()).hexdigest()
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, target)
        elif path.suffix == ".gz":
            destination = (
                CACHE
                / ".duckdb/extensions/v1.4.4/windows_amd64"
                / path.stem.replace(".144", ".duckdb_extension")
            )
            destination.parent.mkdir(parents=True, exist_ok=True)
            with gzip.open(path) as source, destination.open("wb") as target:
                shutil.copyfileobj(source, target)
        elif path.suffix == ".zip":
            with zipfile.ZipFile(path) as archive:
                for member in archive.namelist():
                    if member.startswith(RANKER + "/") and member.endswith((".onnx", ".json")):
                        archive.extract(member, MODELS)
        elif path.suffix in {".onnx", ".json"}:
            repository, revision = item["url"].split("huggingface.co/")[1].split("/resolve/")
            revision = revision.split("/")[0]
            hub = CACHE / "hf/hub" / ("models--" + repository.replace("/", "--"))
            (hub / "refs").mkdir(parents=True, exist_ok=True)
            (hub / "refs/main").write_text(revision, encoding="ascii")
            target = hub / "snapshots" / revision / path.name
            target.parent.mkdir(parents=True, exist_ok=True)
            if not target.exists():
                try:
                    target.hardlink_to(path)
                except OSError:
                    shutil.copyfile(path, target)
            verify(target, item["sha256"])
    print("Source and model checks passed.")


@cache
def activate():
    os.chdir(ROOT)
    CACHE.mkdir(exist_ok=True)
    os.environ.update(
        HOME=str(CACHE),
        USERPROFILE=str(CACHE),
        HF_HOME=str(CACHE / "hf"),
        CUSTOM_TIKTOKEN_CACHE_DIR=str(CACHE / "tiktoken"),
        HF_HUB_OFFLINE="1",
        HF_HUB_DISABLE_TELEMETRY="1",
        LITELLM_LOCAL_MODEL_COST_MAP="True",
        DO_NOT_TRACK="1",
    )
    import platformdirs

    original = platformdirs.user_data_dir

    def project_data(appname, *args, **kwargs):
        return str(CACHE) if appname == "raglite" else original(appname, *args, **kwargs)

    with patch.object(platformdirs, "user_data_dir", project_data):
        import raglite
    from llama_cpp import Llama

    def local_model(cls, repo_id, filename, **kwargs):
        if repo_id + "/" + filename not in {EMBED, CHAT}:
            raise ValueError(f"Unconfigured local model: {repo_id}/{filename}")
        return cls(model_path=str(Path("models") / filename), **kwargs)

    # from_pretrained normally lists the remote repository even in offline mode.
    Llama.from_pretrained = classmethod(local_model)
    return raglite


def configuration(database):
    raglite = activate()
    from rerankers.models.flashrank_ranker import FlashRankRanker

    return raglite.RAGLiteConfig(
        db_url="duckdb:///" + database.as_posix(),
        embedder=f"llama-cpp-python/{EMBED}@512",
        llm=f"llama-cpp-python/{CHAT}@4096",
        chunk_max_size=640,
        reranker=FlashRankRanker(RANKER, verbose=0, cache_dir="models"),
        search_method=raglite.hybrid_search,
    )


if __name__ == "__main__":
    prepare()
