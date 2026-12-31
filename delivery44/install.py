"""Install on Windows from a named, strictly offline wheelhouse. No application imports."""

import gzip
import zipfile
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from .checks import check, read, ROOT, MARK

CACHE = ROOT / ".cache"
VENV = ROOT / ".venv"
PY = VENV / "Scripts/python.exe"


def place(source, dest, info, compressed=False):
    if dest.exists():
        check(dest, info, dest.relative_to(ROOT).as_posix(), True)
        return
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=dest.parent, delete=False) as temp:
        staging = Path(temp.name)
    try:
        with (gzip.open if compressed else open)(source, "rb") as f, staging.open("wb") as g:
            shutil.copyfileobj(f, g, 1024 * 1024)
        check(staging, info, dest.relative_to(ROOT).as_posix(), True)
        staging.rename(dest)  # Windows refuses an existing destination
    finally:
        staging.unlink(missing_ok=True)


def install(assets):
    if (
        sys.platform != "win32"
        or sys.version_info[:3] != (3, 12, 15)
        or sys.maxsize <= 2**32
        or sys.base_prefix != sys.prefix
    ):
        raise ValueError("需要独立 CPython 3.12.15 x64，不能使用虚拟环境充当基础解释器。")
    assets = assets.resolve()
    manifest = read("manifest.json")
    check(ROOT / "requirements-win.lock", manifest["lock"], "requirements-win.lock", True)
    check(Path(sys.executable), manifest["python"], "python/python.exe", True)
    if VENV.exists() and (
        not MARK.is_file() or not PY.is_file() or VENV.is_symlink() or VENV.is_junction()
    ):
        raise ValueError("保留现有 .venv。请在新目录安装。")
    lines = []
    for name, v in manifest["wheels"].items():
        check(assets / "wheels" / name, v, "wheels/" + name, True)
        lines.append(f"{v['name']}=={v['version']} --hash=sha256:{v['sha256']}")
    if {p.name for p in (assets / "wheels").glob("*.whl")} != set(manifest["wheels"]):
        raise ValueError("wheels 目录包含清单外的包，请使用独立离线目录。")
    for name, v in manifest["assets"].items():
        check(assets / name, v, name, True)
    for name, v in read("runtime.json").items():
        if v["source"].startswith("models/"):
            place(assets / v["source"], ROOT / name, v, v["source"].endswith(".gz"))
        else:
            check(ROOT / name, v, name, True)
    for name, v in manifest["assets"].items():
        if name.endswith((".onnx", ".gguf", ".json")):
            place(assets / name, ROOT / name, v)

    # Public sources contain no database. Prepare the same pinned ranker
    # used by local_runtime.configuration during the initial index build.
    from local_runtime import RANKER

    with zipfile.ZipFile(assets / "models" / (RANKER + ".zip")) as archive:
        for member in archive.namelist():
            if member.startswith(RANKER + "/") and member.endswith((".onnx", ".json")):
                dest = ROOT / "models" / member
                dest.parent.mkdir(parents=True, exist_ok=True)
                if dest.exists():
                    if dest.read_bytes() != archive.read(member):
                        raise ValueError("重排资源与离线清单不符，请在新目录重试。")
                else:
                    with archive.open(member) as source, dest.open("xb") as output:
                        shutil.copyfileobj(source, output)
    cache = CACHE / "uv44"
    cache.mkdir(parents=True, exist_ok=True)
    req = CACHE / "wheels44.lock"
    req.write_text("\n".join(sorted(lines)) + "\n", encoding="ascii")
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith(("UV_", "PIP_", "PYTHON", "VIRTUAL_ENV"))
    }
    env.update(
        UV_CACHE_DIR=str(cache),
        UV_OFFLINE="1",
        UV_LINK_MODE="copy",
        UV_NO_PROGRESS="1",
        PYTHONNOUSERSITE="1",
        PYTHONUTF8="1",
        PYTHONDONTWRITEBYTECODE="1",
    )

    def uv(*args):
        result = subprocess.run(
            ["uv", "--no-config", "--offline", "--no-python-downloads", *args],
            env=env,
            capture_output=True,
        )
        if result.returncode:
            # Do not log local absolute paths, index settings or secrets.
            raise ValueError(
                "uv "
                + str(args[0])
                + " 失败。请确认空间、离线包、Python 与 uv 版本，在新的空目录重试。"
            )

    if not VENV.exists():
        uv("venv", "--python", sys.executable, VENV)
        MARK.write_text("offline-44\n", encoding="ascii")
        print("已新建项目 .venv，禁用联网和全局 uv 缓存。", flush=True)
    else:
        if MARK.read_text("ascii") != "offline-44\n":
            raise ValueError("未知的安装标记。")
        print("复检本目录已有的 4.4 环境。", flush=True)
    uv(
        "pip",
        "install",
        "--python",
        PY,
        "--no-index",
        "--no-build",
        "--find-links",
        assets / "wheels",
        "--require-hashes",
        "-r",
        req,
    )
    uv("pip", "check", "--python", PY)
    print(f"{len(lines)} 项锁定依赖已核验，uv pip check 通过。", flush=True)
    env["VR_RECALL_MODELS"] = str(ROOT / "models/recall")
    if subprocess.call([PY, "-B", "-X", "utf8", "-m", "vr.index"], env=env):
        raise ValueError("索引构建失败，请确认离线资源与磁盘空间。")
    check(ROOT / "results/main-chunks.json", read("runtime.json")["results/main-chunks.json"],
          "results/main-chunks.json", True)
    from .checks import record_database

    record_database()
    return subprocess.call([PY, "-B", "-X", "utf8", "-m", "desk43", "--check"], env=env)


if __name__ == "__main__":
    try:
        sys.exit(install(Path(sys.argv[1])))
    except (OSError, ValueError, KeyError) as exc:
        print(
            (
                str(exc)
                if isinstance(exc, ValueError)
                else "离线清单或文件访问失败，请检查目录、权限和空间。"
            ),
            file=sys.stderr,
        )
        sys.exit(1)
