"""Inventory checks shared by the offline installer and the local entry point."""

import hashlib
from importlib.metadata import distributions
import json
import os
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
HERE = ROOT / "delivery44"
LOCAL = ROOT / "models/extras"
MARK = ROOT / ".cache/installed44"
DATABASE = ".cache/main-9dffd94ff5eb.db"
REPAIR = "请按安装方式重新运行 setup.ps1 或 setup.ps1 -OfflineAssets <目录>，再执行 start-versionrag.cmd --check。"


def read(name):
    return json.loads((HERE / name).read_bytes())


def select_models():
    """Isolated installs must never resolve a model from a sibling repository."""
    if os.environ.get("VR_RECALL_MODELS"):
        return Path(os.environ["VR_RECALL_MODELS"]).resolve()
    return ROOT / "models/recall" if MARK.is_file() else LOCAL


def database():
    # The public repository builds the DB locally. Build statistics (e.g. cache
    # hits) can differ, so validate the pointer separately from immutable files.
    pointer = json.loads((ROOT / "results/main.json").read_bytes())
    if pointer.get("database") != DATABASE or not (ROOT / DATABASE).is_file():
        raise ValueError("主索引缺失或路径不符。" + REPAIR)
    return ROOT / DATABASE


def record_database():
    db = database()
    receipt = ROOT / ".cache/database44.json"
    if receipt.exists():
        check(db, json.loads(receipt.read_bytes()), DATABASE, True)
        return
    with db.open("rb") as f:
        info = {"sha256": hashlib.file_digest(f, "sha256").hexdigest(), "bytes": db.stat().st_size}
    with receipt.open("x", encoding="utf8") as f:
        json.dump(info, f)


def check(file, item, label, deep):
    try:
        if file.is_file() and file.stat().st_size == item["bytes"]:
            if not deep:
                return
            with file.open("rb") as f:
                if hashlib.file_digest(f, "sha256").hexdigest() == item["sha256"]:
                    return
    except OSError:
        pass
    raise ValueError("缺少、不可读或校验失败 " + label + "。" + REPAIR)


def dependencies(manifest):
    def normalize(name):
        return re.sub(r"[-_.]+", "-", name.lower())

    installed = {normalize(d.name): d.version for d in distributions()}
    wrong = [
        v["name"] + "==" + v["version"]
        for v in manifest["wheels"].values()
        if installed.get(v["name"]) != v["version"]
    ]
    if wrong:
        raise ValueError("Python 依赖缺失或版本不符 " + ", ".join(wrong) + "。" + REPAIR)


def preflight(deep):
    manifest = read("manifest.json")
    check(ROOT / "requirements-win.lock", manifest["lock"], "requirements-win.lock", deep)
    if deep:
        dependencies(manifest)
    receipt = ROOT / ".cache/database44.json"
    if not receipt.is_file():
        raise ValueError("请先完成当前版本安装并生成本地主库校验记录。" + REPAIR)
    check(database(), json.loads(receipt.read_bytes()), DATABASE, deep)
    for label, info in read("runtime.json").items():
        check(ROOT / label, info, label, deep)
    for label, info in manifest["assets"].items():
        if label.startswith("models/recall/"):
            name = label.removeprefix("models/recall/")
            check(
                Path(os.environ["VR_RECALL_MODELS"]) / name, info, "VR_RECALL_MODELS/" + name, False
            )
        elif label.endswith(".gguf"):
            check(ROOT / label, info, label, False)
    # desk43.local.resources(deep=True) performs the four model SHA checks.
