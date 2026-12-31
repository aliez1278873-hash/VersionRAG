from hashlib import sha256
from pathlib import Path
import subprocess
import os
import pytest

from delivery44 import checks, export, install
from desk43.local import Local


@pytest.fixture
def layout(monkeypatch, tmp_path):
    root = tmp_path / "fresh"
    root.mkdir()
    monkeypatch.delenv("VR_RECALL_MODELS", raising=False)
    for k, p in dict(
        ROOT=root,
        MARK=root / ".cache/installed44",
        LOCAL=root / "models/extras",
        HERE=root / "delivery44",
    ).items():
        monkeypatch.setattr(checks, k, p)
    return root


@pytest.mark.parametrize("marker", [".venv", "models/extras"])
def test_no_development_fallback(layout, marker, monkeypatch):
    (layout / marker).mkdir(parents=True)
    assert checks.select_models() == layout / "models/extras"
    custom = layout / "explicit"
    monkeypatch.setenv("VR_RECALL_MODELS", str(custom))
    assert checks.select_models() == custom


def test_offline_model_layout(layout):
    checks.MARK.parent.mkdir()
    checks.MARK.write_text("offline-44")
    assert checks.select_models() == layout / "models/recall"


def test_local_fingerprint(layout):
    import json

    (layout / "results").mkdir()
    (layout / "results/main.json").write_text(json.dumps(dict(database=checks.DATABASE)))
    db = layout / checks.DATABASE
    db.parent.mkdir()
    db.write_bytes(b"original")
    checks.record_database()
    checks.record_database()
    db.write_bytes(b"tampered")
    with pytest.raises(ValueError, match="--check"):
        checks.record_database()


def test_feedback_dir(monkeypatch, tmp_path):
    monkeypatch.setenv("VERSIONRAG_FEEDBACK_DIR", str(tmp_path))
    for p in (None, tmp_path / "override"):
        app = Local(p)
        try:
            assert app.feedback == (p or tmp_path)
        finally:
            app.close()


def test_hash_and_repair_without_replacement(tmp_path, monkeypatch):
    monkeypatch.setattr(install, "ROOT", tmp_path)
    src = tmp_path / "source"
    dst = tmp_path / "model"
    src.write_bytes(b"original")
    info = export.info(src, "fixture")
    install.place(src, dst, info)
    install.place(src, dst, info)
    dst.write_bytes(b"modified")
    with pytest.raises(ValueError, match="--check"):
        install.place(src, dst, info)
    assert dst.read_bytes() == b"modified"
    with pytest.raises(ValueError, match="model"):
        checks.check(tmp_path / "absent", info, "model", False)


def test_missing_dependency(monkeypatch):
    monkeypatch.setattr(checks, "distributions", lambda: [])
    with pytest.raises(ValueError, match="duckdb==1.4.4"):
        checks.dependencies(checks.read("manifest.json"))


def test_inventory_locked():
    m = checks.read("manifest.json")
    assert {w["name"]: w["version"] for w in m["wheels"].values()} == export.pinned()
    assert len(m["wheels"]) == 137 and len(m["assets"]) == 8
    assert m["lock"]["sha256"] == sha256(Path("requirements-win.lock").read_bytes()).hexdigest()
    for name, info in checks.read("runtime.json").items():
        if not info["source"].startswith("models/"):
            checks.check(Path(name), info, name, True)
        else:
            assert info["source"] in m["assets"]


@pytest.mark.skipif(os.name != "nt", reason="Windows ACL")
def test_no_tempfile_retry_on_denied_access(tmp_path, monkeypatch):
    import win32file
    from desk43 import feedback

    def denied(*args):
        raise win32file.error(5, "CreateFile", "Access denied")

    with monkeypatch.context() as change:
        change.setattr(win32file, "CreateFile", denied)
        change.setattr(
            feedback.tempfile, "NamedTemporaryFile", lambda **kw: pytest.fail("unbounded retry")
        )
        with pytest.raises(OSError, match="directory unavailable"):
            feedback.publish(tmp_path / "synthetic.json", {})
    assert not list(tmp_path.iterdir())
    feedback.publish(tmp_path / "synthetic.json", {})
    assert (tmp_path / "synthetic.json").read_bytes() == b"{}"


def test_wheel_no_unverified_entry(tmp_path):
    dist = tmp_path / "demo-1.dist-info"
    dist.mkdir()
    (dist / "WHEEL").write_text("Tag: py3-none-any\n")
    (dist / "RECORD").write_text("sample.py,sha256=changed,3\n")
    (tmp_path / "sample.py").write_bytes(b"abc")
    with pytest.raises(ValueError, match="RECORD mismatch"):
        export.pack_wheel(dist, tmp_path)


def test_cmd_standalone_does_not_try_sibling(tmp_path, monkeypatch):
    (tmp_path / "delivery44").mkdir()
    (tmp_path / "delivery44/standalone").touch()
    (tmp_path / "start-versionrag.cmd").write_bytes(Path("start-versionrag.cmd").read_bytes())
    monkeypatch.delenv("VERSIONRAG_PYTHON", raising=False)
    r = subprocess.run(
        ["cmd", "/d", "/c", "start-versionrag.cmd", "--check"], cwd=tmp_path, capture_output=True
    )
    assert r.returncode == 1 and b"OfflineAssets" in r.stdout and b"Legacy" not in r.stdout
