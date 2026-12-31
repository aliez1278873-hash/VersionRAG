"""Maintainer-side export from explicitly named offline sources. No venv files."""

import argparse
import base64
import csv
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import shutil
import zipfile

from local_runtime import check_source, verify

LOCK = Path("requirements-win.lock")
RECALL = {
    "q3": "qwen.gguf",
    "mini": "minilm/model_quint8_avx2.onnx",
    "tokenizer": "minilm/tokenizer.json",
}
RUNTIME = ("bge-small-en-v1.5-q8_0.gguf", "cl100k_base.tiktoken", "fts.144.gz", "vss.144.gz", "ms-marco-MiniLM-L-12-v2.zip")


def info(path, source):
    with path.open("rb") as stream:
        return dict(
            source=source,
            bytes=path.stat().st_size,
            sha256=hashlib.file_digest(stream, "sha256").hexdigest(),
        )


def pinned():
    pins = {}
    for line in LOCK.read_text("utf8").splitlines():
        if line.startswith("./raglite-"):
            name, version = "raglite", line.split("-")[-1]
        elif line.startswith("llama-cpp-python @ "):
            name, version = "llama-cpp-python", line.split("/llama_cpp_python-")[1].split("-")[0]
        else:
            name, version = line.split("==")
        if name in pins:
            raise ValueError(name)
        pins[name] = version
    return pins


def pack_wheel(dist, dest):
    """Re-zip the original wheel entries only. Never include installed/derived files."""
    wheel = (dist / "WHEEL").read_text("utf8")
    tags = re.findall(r"^Tag: (.+)$", wheel, re.M)
    if not tags or any(not re.fullmatch(r"[\w.]+-[\w.]+-[\w.]+", t) for t in tags):
        raise ValueError(dist.name)
    tag = "py2.py3-none-any" if tags == ["py2-none-any", "py3-none-any"] else tags[0]
    file = dest / (dist.name.removesuffix(".dist-info") + "-" + tag + ".whl")
    with (dist / "RECORD").open(encoding="utf8", newline="") as stream:
        entries = list(csv.reader(stream))
    seen = set()
    with zipfile.ZipFile(file, "x") as archive:
        for filename, checksum, size in sorted(entries):
            rel = PurePosixPath(filename)
            if (
                rel.is_absolute()
                or ".." in rel.parts
                or "\\" in filename
                or ":" in filename
                or rel.as_posix() != filename
                or filename in seen
            ):
                raise ValueError(filename)
            seen.add(filename)
            path = dist.parent / rel
            if not path.resolve().is_relative_to(dist.parent.resolve()):
                raise ValueError(filename)
            data = path.read_bytes()
            actual = "sha256=" + base64.urlsafe_b64encode(
                hashlib.sha256(data).digest()
            ).decode().rstrip("=")
            if filename != dist.name + "/RECORD" and (checksum != actual or str(len(data)) != size):
                raise ValueError("RECORD mismatch: " + filename)
            archive.writestr(zipfile.ZipInfo(filename), data)
    if dist.name + "/RECORD" not in seen:
        raise ValueError("missing RECORD")
    return file


def export(assets, cache, recall, base):
    check_source()
    assets.mkdir(parents=True, exist_ok=False)
    manifest = {"lock": info(LOCK, "requirements-win.lock"), "wheels": {}, "assets": {}}
    # Standalone managed CPython distribution, not Scripts/site-packages of a venv.
    if (base / "pyvenv.cfg").exists() or not (base / "python312.dll").is_file():
        raise ValueError("Need standalone CPython 3.12 x64, not a virtual environment")
    if any(
        not re.fullmatch(r"pip|pip-[\d.]+\.dist-info|README\.txt", p.name)
        for p in (base / "Lib/site-packages").iterdir()
    ):
        raise ValueError("Base interpreter has additional packages")
    shutil.copytree(base, assets / "python", ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    manifest["python"] = info(
        assets / "python/python.exe", "uv managed CPython 3.12.15 Windows x64 / standalone"
    )
    dest = assets / "wheels"
    dest.mkdir()
    pins = pinned()
    for dist in sorted((cache / "archive-v0").glob("*/*.dist-info")):
        name, version = dist.name.removesuffix(".dist-info").rsplit("-", 1)
        name = re.sub(r"[-_.]+", "-", name.lower())
        if pins.get(name) != version:
            continue
        file = pack_wheel(dist, dest)
        row = info(file, "uv archive-v0 / RECORD")
        row.update(name=name, version=version, record=info(dist / "RECORD", "")["sha256"])
        manifest["wheels"][file.name] = row
        pins.pop(name)
    if pins:
        raise ValueError("Missing wheels: " + str(pins))

    def stage(src, relative, sha, source):
        target = assets / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        if not src.is_file():
            raise ValueError("Missing asset: " + relative)
        shutil.copyfile(src, target)
        verify(target, sha)
        manifest["assets"][relative] = info(target, source)

    for item in json.loads(Path("assets.json").read_bytes()):
        if item["name"] in RUNTIME:
            relative = "models/" + item["name"]
            stage(Path(relative), relative, item["sha256"], item["url"])
    weights = json.loads(Path("runs/002-index/index.json").read_bytes())["models"]
    for key, filename in RECALL.items():
        stage(
            recall / filename,
            "models/recall/" + filename,
            weights[key]["sha256"],
            "VR_RECALL_MODELS/" + filename + " (runs/002-index/index.json)",
        )
    return json.dumps(manifest, sort_keys=True, ensure_ascii=False, indent=2) + "\n"


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    for k in ("out", "cache", "recall", "base"):
        parser.add_argument("--" + k, type=Path, required=True)
    a = parser.parse_args()
    data = export(a.out, a.cache, a.recall, a.base.resolve())
    (a.out / "inventory.json").write_bytes(data.encode())
    print("Verified offline export. Compare inventory.json with delivery44/manifest.json.")
