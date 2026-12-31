"""V43-1. Synthetic service receipts and isolated temporary stores only."""

from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPConnection
from pathlib import Path
import json
import os
import secrets
from threading import Barrier, Thread

import pytest
from desk43.local import Local, Problem
from desk43.server import Server

VOTE = dict(solved=True, reason="结论清楚", note="本机合成反馈")


def grant(app, rid=None):
    rid = rid or secrets.token_hex(16)
    app.receipts[rid] = dict(
        request_id=rid, target=None, version="2", direction="forward", action="mapping"
    )
    return rid


def fingerprint(path):
    meta = path.stat()
    return path.read_bytes(), meta.st_ino, meta.st_mtime_ns


@pytest.fixture
def app(tmp_path):
    local = Local(tmp_path / "votes")
    try:
        yield local
    finally:
        local.close()


def test_ack_loss_on_restart(app, monkeypatch):
    rid = grant(app)
    assert app.save(rid, **VOTE) == {"saved": True, "id": rid}
    path = app.feedback / (rid + ".json")
    before = fingerprint(path)
    assert rid not in app.receipts
    second = Local(app.feedback)
    try:

        def forbidden(*a, **kw):
            pytest.fail("Replay must never create or write")

        from desk43 import feedback

        monkeypatch.setattr(feedback, "publish", forbidden)
        for local in (app, second):
            assert local.save(rid, **VOTE) == {"saved": True, "id": rid, "replayed": True}
            assert fingerprint(path) == before
        assert list(app.feedback.iterdir()) == [path]
    finally:
        second.close()


@pytest.mark.parametrize(
    "delta", [{"solved": False}, {"reason": "其他"}, {"note": "本机合成反馈 "}, {"note": ""}]
)
def test_conflicting_retry(app, delta):
    rid = grant(app)
    app.save(rid, **VOTE)
    dest = app.feedback / (rid + ".json")
    before = fingerprint(dest)
    with pytest.raises(Problem) as exc:
        app.save(rid, **(VOTE | delta))
    assert exc.value.status == 409 and exc.value.code == "conflict"
    assert fingerprint(dest) == before
    assert app.save(rid, **VOTE)["replayed"]


def test_parallel_clients_one_vote(app):
    rid = grant(app)
    barrier = Barrier(8)

    def attempt(i):
        barrier.wait(timeout=10)
        try:
            return app.save(rid, **(VOTE | {"solved": bool(i % 2)})).get("replayed", False)
        except Problem as exc:
            return exc.status

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(attempt, range(8)))
    assert results.count(False) == 1 and results.count(True) == 3 and results.count(409) == 4
    assert len(list(app.feedback.iterdir())) == 1


@pytest.mark.parametrize(
    "rid",
    [
        "../votes",
        "..\\x",
        "../" + "0" * 32,
        "a" * 32 + ".json",
        "C:\\foo",
        "B" * 32,
        "a" * 32 + "\n",
        "a" * 31,
        "a" * 32 + ":secret",
        "f" * 33,
    ],
)
def test_invalid_never_uses_path(app, rid):
    grant(app, rid)  # Even a broken private fixture must never reach filesystem operations.
    app.feedback = object()
    with pytest.raises(Problem) as exc:
        app.save(rid, **VOTE)
    assert exc.value.status in (400, 410)
    assert type(app.feedback) is object


@pytest.mark.parametrize(
    "fault",
    [
        "truncated",
        "invalid-utf8",
        "duplicate-key",
        "extra-key",
        "bad-id",
        "not-bool",
        "unknown-reason",
        "bad-version",
        "bad-direction",
        "bad-action",
        "long-note",
        "inconsistent",
        "null",
        "deep",
        "large",
        "not-file",
    ],
)
def test_unverifiable_protected(app, fault):
    rid = grant(app)
    app.feedback.mkdir()
    record = {**app.receipts[rid], **VOTE}
    corrupt = {
        "extra-key": {"q": "private"},
        "bad-id": {"request_id": "0" * 32},
        "not-bool": {"solved": 1},
        "unknown-reason": {"reason": "?"},
        "bad-version": {"version": 2},
        "bad-direction": {"direction": []},
        "bad-action": {"action": "invented"},
        "long-note": {"note": "x" * 401},
        "inconsistent": {"direction": "reverse"},
    }
    data = json.dumps(record | corrupt.get(fault, {}), ensure_ascii=False).encode()
    raw = {
        "truncated": data[:-2],
        "invalid-utf8": b"\xff",
        "duplicate-key": b'{"solved": false,' + data[1:],
        "null": b"null",
        "deep": b"[" * 1500 + b"]" * 1500,
        "large": b" " * 20000 + data,
    }.get(fault, data)
    dest = app.feedback / (rid + ".json")
    if fault == "not-file":
        dest.mkdir()
    else:
        dest.write_bytes(raw)
    for _ in range(2):
        with pytest.raises(Problem) as exc:
            app.save(rid, **VOTE)
        assert exc.value.code == "unverified"
        app.receipts.clear()
    assert dest.is_dir() if fault == "not-file" else dest.read_bytes() == raw


def test_metadata_mismatch_while_authorized(app):
    rid = grant(app)
    app.feedback.mkdir()
    alternate = {**app.receipts[rid], **VOTE, "action": "answer"}
    dest = app.feedback / (rid + ".json")
    dest.write_text(json.dumps(alternate), encoding="utf8")
    before = fingerprint(dest)
    with pytest.raises(Problem, match="unverified"):
        app.save(rid, **VOTE)
    assert rid in app.receipts and fingerprint(dest) == before


def test_existing_link_rejected(app, tmp_path):
    rid = grant(app)
    app.feedback.mkdir()
    outside = tmp_path / "other"
    outside.write_text(json.dumps({**app.receipts[rid], **VOTE}), encoding="utf8")
    os.link(outside, app.feedback / (rid + ".json"))
    before = fingerprint(outside)
    with pytest.raises(Problem, match="unverified"):
        app.save(rid, **VOTE)
    assert fingerprint(outside) == before


def test_unknown_and_unspent_lost_on_restart(app):
    pending = grant(app)
    restarted = Local(app.feedback)
    try:
        for token in (pending, secrets.token_hex(16)):
            with pytest.raises(Problem) as exc:
                restarted.save(token, **VOTE)
            assert exc.value.status == 410
        assert not app.feedback.exists()
    finally:
        restarted.close()


def test_storage_failure_then_retry(app, monkeypatch):
    rid = grant(app)
    with monkeypatch.context() as m:

        def full(*args):
            raise OSError("disk full")

        m.setattr(os, "fsync", full)
        with pytest.raises(Problem) as exc:
            app.save(rid, **VOTE)
        assert exc.value.code == "feedback" and rid in app.receipts
        assert not list(app.feedback.iterdir())
    assert app.save(rid, **VOTE) == dict(id=rid, saved=True)


def test_late_writer_cannot_replace_first(app, monkeypatch):
    from desk43 import feedback

    rid = grant(app)
    winner = Local(app.feedback)
    grant(winner, rid)
    real = feedback.publish

    def race(path, record):
        monkeypatch.setattr(feedback, "publish", real)
        winner.save(rid, **(VOTE | {"solved": False}))
        real(path, record)

    try:
        monkeypatch.setattr(feedback, "publish", race)
        with pytest.raises(Problem, match="conflict"):
            app.save(rid, **VOTE)
        files = list(app.feedback.iterdir())
        assert len(files) == 1 and json.loads(files[0].read_bytes())["solved"] is False
    finally:
        winner.close()


def test_http_contract_no_echo(tmp_path):
    app = Local(tmp_path / "votes")
    rid = grant(app)
    with Server(0, app) as server:
        thread = Thread(target=server.serve_forever, args=(0.05,), daemon=True)
        thread.start()

        def post(**updates):
            conn = HTTPConnection(*server.server_address, timeout=5)
            try:
                conn.request(
                    "POST",
                    "/api/feedback",
                    json.dumps({"rid": rid, **VOTE, **updates}),
                    {"Content-Type": "application/json", "X-VersionRAG": "local"},
                )
                response = conn.getresponse()
                data = json.loads(response.read())
                assert no_private_fields(data)
                return response.status, data
            finally:
                conn.close()

        try:
            assert post(solved=1)[0] == 400
            assert post() == (200, {"saved": True, "id": rid})
            assert post() == (200, {"saved": True, "id": rid, "replayed": True})
            assert post(reason="其他")[0] == 409
            assert post(rid="0" * 32)[0] == 410
            assert post(rid="../../injected")[0] in (400, 410)
            assert post(note="a" * 401)[0] == 400
            assert post(question="secret")[0] == 400
        finally:
            server.shutdown()
            thread.join()


def test_synthetic_legacy_receipts(app):
    """Exercise the eight-field format without an active in-memory token."""
    app.feedback.mkdir()
    for target, version, direction, action in (
        (None, "1", "single", "answer"),
        ("2.10.6", "2", "forward", "partial"),
        ("1.10.15", "1", "reverse", "mapping"),
        (None, None, "compare", "reference"),
        (None, None, "clarify", "clarify"),
        (None, None, "unsupported", "unsupported"),
    ):
        rid = secrets.token_hex(16)
        record = dict(
            request_id=rid, target=target, version=version, direction=direction,
            action=action, **VOTE
        )
        dest = app.feedback / (rid + ".json")
        dest.write_text(json.dumps(record, ensure_ascii=False), encoding="utf8")
        before = fingerprint(dest)
        assert app.save(rid, **VOTE)["replayed"]
        assert before == fingerprint(dest)


def test_transient_unreadable_does_not_mean_missing(app, monkeypatch):
    rid = grant(app)
    app.save(rid, **VOTE)
    dest = app.feedback / (rid + ".json")
    before = fingerprint(dest)
    with monkeypatch.context() as m:
        real_open = Path.open

        def locked(path, *args, **kwargs):
            if path == dest:
                raise PermissionError("injected file lock")
            return real_open(path, *args, **kwargs)

        m.setattr(Path, "open", locked)
        with pytest.raises(Problem, match="unverified") as exc:
            app.save(rid, **VOTE)
        assert exc.value.status == 503
    assert app.save(rid, **VOTE)["replayed"] and before == fingerprint(dest)


def test_removed_file_is_not_confirmed_from_memory(app):
    rid = grant(app)
    app.save(rid, **VOTE)
    (app.feedback / (rid + ".json")).unlink()
    with pytest.raises(Problem, match="expired"):
        app.save(rid, **VOTE)
    assert not list(app.feedback.iterdir())


def test_permission_denied_before_staging(app, monkeypatch):
    from desk43 import feedback

    rid = grant(app)
    with monkeypatch.context() as m:

        def denied(*a, **kw):
            raise PermissionError("injected read-only store")

        m.setattr(feedback.tempfile, "NamedTemporaryFile", denied)
        with pytest.raises(Problem, match="feedback"):
            app.save(rid, **VOTE)
        assert rid in app.receipts and not list(app.feedback.iterdir())
    assert app.save(rid, **VOTE) == {"saved": True, "id": rid}


def no_private_fields(data):
    text = json.dumps(data, ensure_ascii=False)
    return (
        VOTE["note"] not in text
        and VOTE["reason"] not in text
        and not {"solved", "reason", "note"} & data.keys()
    )
