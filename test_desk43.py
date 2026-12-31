"""Local UI contract. No inference stubs. Explicit offline and timeout fault injection only."""

from copy import deepcopy
from http.client import HTTPConnection
from pathlib import Path
from secrets import token_hex
from threading import Event, Thread
import json
import pytest

from desk43.local import Local, Problem, project, validate, resources
from desk43.server import Server, ASSETS


@pytest.fixture(scope="module")
def sample_answers():
    from phase3.qa import Service

    service = Service()
    try:
        return [
            service.answer("V2 model_dump() 如何按别名输出？"),
            service.answer("V2 迁移到 V1，model_dump 怎么改？"),
            service.answer("如何使用 Pydantic V3？"),
        ]
    finally:
        service.engine.db.close()


def test_projection(sample_answers):
    total = 0
    for x in sample_answers:
        total += 1
        d = project(x)
        assert d["route"] == x["trace"]["route"]
        for k in ("action", "visible", "complete", "called"):
            assert d[k] == x[k]
        assert not {"proposal", "trace", "prompt", "raw", "items"}.intersection(d)
        assert "共同使用的结果" not in x["visible"] or any(
            "共同使用的结果" in note for note in d["notes"]
        )
        assert sorted(i for r in d["requests"] for i in r["parts"]) == list(
            range(1, len(d["parts"]) + 1)
        )
        for r, s in zip(d["requests"], x["requests"], strict=True):
            assert all(s[k] == v for k, v in r.items())
        for p, src in zip(d["parts"], x["parts"], strict=True):
            assert all(
                p[k] == src[k]
                for k in ("clause", "subject", "aspect", "status", "statement", "request_id")
            )
            for n, ref in zip(p["refs"], src["sources"], strict=True):
                s = d["sources"][n - 1]
                # Window records also carry internal chunk offsets, which are not public.
                public = {"path", "tag", "version", "start", "end", "text", "url"}
                assert public <= ref.keys() <= public | {"id", "a", "b", "heading"}
                assert set(s) == public | {"number", "first", "lines"}
                assert all(s[k] == ref[k] for k in public)
                rows = Path(s["path"]).read_text("utf8").splitlines()
                assert s["text"].splitlines() == rows[s["start"] - 1 : s["end"]]
                assert s["lines"] == rows[s["first"] - 1 : s["end"] + 3]
    assert total == 3


@pytest.mark.parametrize(
    "field,value",
    [
        ("version", "0"),
        ("path", "../README.md"),
        ("url", "javascript:x"),
        ("text", "wrong"),
        ("tag", "v42"),
    ],
)
def test_tampered_citation(field, value, sample_answers):
    x = deepcopy(next(x for x in sample_answers if any(p["sources"] for p in x["parts"])))
    p = next(p for p in x["parts"] if p["sources"])
    p["sources"][0][field] = value
    with pytest.raises(Problem, match="corpus"):
        project(x)


@pytest.mark.parametrize(
    "q,target",
    [
        (None, None),
        (" ", None),
        ("a" * 601, None),
        ("\0", None),
        ("a", "2"),
        ("a", []),
        ("\ud800", None),
    ],
)
def test_reject_invalid(q, target):
    with pytest.raises(Problem, match="input"):
        validate(q, target)


def test_model_exception_keeps_independent_sources(sample_answers):
    # Failure injection only. Keep a real fact plus the upstream model failure notice.
    x = deepcopy(next(x for x in sample_answers if any(p["status"] == "fact" for p in x["parts"])))
    x["model_error"] = "RuntimeError"
    x["visible"] += "\n模型运行异常。请稍后重试，原文核查结果仍可使用。"
    d = project(x)
    assert d["model_error"] and d["sources"] and "模型运行异常" in d["notes"][-1]


@pytest.mark.parametrize("failure", ["model", "corpus", "index"])
def test_offline(monkeypatch, tmp_path, failure):
    from phase3 import proofs
    from phase3.resources import WEIGHTS

    absent = tmp_path / "absent"
    if failure == "model":
        monkeypatch.setitem(WEIGHTS, "mini", (absent, ""))
    if failure == "corpus":
        monkeypatch.setattr(proofs, "MANIFEST", absent)
    if failure == "index":
        real = Path.stat

        def stat(p, *args, **kwargs):
            if p.name == "bge.npz":
                raise FileNotFoundError()
            return real(p, *args, **kwargs)

        monkeypatch.setattr(Path, "stat", stat)
    with pytest.raises(Problem, match=failure):
        resources()


def test_busy_while_timed_out(monkeypatch, tmp_path):
    done = Event()
    app = Local(tmp_path)

    def delayed_failure(*unused):
        done.wait(5)
        raise Problem("model")

    monkeypatch.setattr(app, "invoke", delayed_failure)
    try:
        with pytest.raises(Problem, match="timeout"):
            app.ask("x", None, timeout=0.01)
        with pytest.raises(Problem, match="busy"):
            app.ask("x", None)
        assert not app.receipts
    finally:
        done.set()
        app.close()


@pytest.fixture
def http(tmp_path):
    with Server(0, Local(tmp_path)) as server:
        t = Thread(target=server.serve_forever, args=(0.05,), daemon=True)
        t.start()

        def call(path="/api/ask", body=None, **extra):
            conn = HTTPConnection(*server.server_address, timeout=15)
            headers = {"Content-Type": "application/json", "X-VersionRAG": "local", **extra}
            conn.request(
                "GET" if body is None else "POST",
                path,
                json.dumps(body) if body is not None else None,
                headers,
            )
            res = conn.getresponse()
            assert res.getheader("Cache-Control") == "no-store"
            assert "frame-ancestors 'none'" in res.getheader("Content-Security-Policy")
            data = res.read()
            conn.close()
            return res.status, data

        yield call
        server.shutdown()
        t.join()


def test_static_allowlist(http):
    for path in ASSETS:
        code, data = http(path)
        assert code == 200 and data
    for path in (
        "/../README.md",
        "/api/source?path=README.md",
        "/feedback-local",
        "/index.html",
        "/api/ask",
    ):
        assert http(path)[0] == 404
    assert http("/api/status")[0] == 200


@pytest.mark.parametrize(
    "headers",
    [
        {"Host": "external.invalid"},
        {"Origin": "http://localhost"},
        {"X-VersionRAG": ""},
        {"Content-Type": "text/plain"},
    ],
)
def test_browser_origin(http, headers):
    assert http(body={"q": "x", "target": None}, **headers)[0] == 403


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"q": " ", "target": None},
        {"q": "x", "target": "2.6.4"},
        {"q": "x", "target": None, "mode": "A"},
        [1],
    ],
)
def test_bad_body(http, body):
    assert http(body=body)[0] == 400


def test_feedback_only_known_once(tmp_path):
    app = Local(tmp_path)
    try:
        with pytest.raises(Problem, match="expired"):
            app.save("../x", False, "其他", "")
        rid = token_hex(16)
        app.receipts[rid] = dict(
            request_id=rid, target=None, version="2", direction="single", action="answer"
        )
        for args in [(True, "reason", ""), (1, "其他", ""), (False, "其他", "1" * 401)]:
            with pytest.raises(Problem, match="input"):
                app.save(rid, *args)
        assert not list(tmp_path.iterdir())
        with pytest.raises(Problem, match="feedback"):
            app.save(rid, False, "其他", "\ud800")
        assert app.save(rid, False, "其他", "<test>")["saved"]
        obj = json.loads((tmp_path / (rid + ".json")).read_bytes())
        assert set(obj) == {
            "request_id",
            "target",
            "version",
            "direction",
            "action",
            "solved",
            "reason",
            "note",
        }
        assert obj["note"] == "<test>"
        before = (tmp_path / (rid + ".json")).read_bytes()
        with pytest.raises(Problem, match="conflict") as conflict:
            app.save(rid, True, "其他", "")
        assert conflict.value.status == 409
        assert (tmp_path / (rid + ".json")).read_bytes() == before
        assert len(list(tmp_path.iterdir())) == 1
    finally:
        app.close()
