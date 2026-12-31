"""Only UI projection and local I/O. No alternate answer, grading or routing logic."""

from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
import hashlib
import os
from pathlib import Path
import secrets
from threading import Lock
from time import perf_counter

from . import feedback
from .feedback import VERSIONS, REASONS

ROOT = Path(__file__).resolve().parents[1]
HELP = {
    "model": "本地模型不可用。请恢复已配置的 Qwen3、BGE、MiniLM 和分词器文件，再重试。若替换过权重，请重启服务。",
    "index": "索引不可用。请恢复 runs/002-index 和 .cache 中的原只读数据库，关闭占用数据库的写入程序后重试。",
    "corpus": "本地文档缺失或校验不符。请恢复 corpus 目录内的原始快照和清单，再重试。",
    "setup": "本地环境未就绪。请在项目目录运行启动检查，确认虚拟环境与 DuckDB 扩展可用后重启。",
    "busy": "本机正在处理另一条请求。请稍候重试，当前问题已保留。",
    "timeout": "本次等待超时。后台任务可能仍在完成，请稍后重试。长时间无响应时，请重启本地服务。",
    "service": "本次查证未成功。请重试，如仍失败请运行启动检查并重启本地服务。",
    "feedback": "反馈未保存。请检查反馈目录的写入权限和剩余空间，恢复后在原弹窗重试。",
    "feedback_input": "请核对是否解决、原因和说明。说明最多 400 字，请勿包含无效字符。",
    "unverified": "无法核实本机反馈记录。请检查原文件和读取权限后重试，系统不会覆盖原记录。",
    "conflict": "该编号已有不同内容的反馈。原反馈已保留，本次修改未保存。请按首次提交的内容重试以确认。",
    "expired": "该反馈入口已失效。请重新查证后提交反馈。",
    "input": "请检查问题和版本选择。问题应为 1 至 600 个字符。",
    "denied": "只允许本地界面访问。",
}


class Problem(Exception):
    def __init__(self, code, status=503):
        super().__init__(code)
        self.code, self.status = code, status


def validate(q, target):
    if (
        not isinstance(q, str)
        or not q.strip()
        or len(q) > 600
        or target not in VERSIONS
        or "\0" in q
    ):
        raise Problem("input", 400)
    try:
        q.encode("utf8")
    except UnicodeError:
        raise Problem("input", 400) from None


def resources(deep=False):
    """Offline asset presence on every request. Full hash checks on --check."""
    category = "setup"
    try:
        from phase3.resources import WEIGHTS, weight, read
        from phase3.proofs import documents, source

        category = "model"
        for k in ("q3", "mini", "tokenizer", "bge"):
            if WEIGHTS[k][0].stat().st_size == 0:
                raise Problem(category)
            if deep:
                weight(k)
        category = "index"
        folder = ROOT / "runs" / read("phase3/config.json")["index"]
        meta = read(folder / "index.json")
        for k in ("bge", "mini"):
            file = folder / (k + ".npz")
            if not file.stat().st_size or (
                deep and hashlib.sha256(file.read_bytes()).hexdigest() != meta["indexes"][k]["sha"]
            ):
                raise Problem(category)
        if (
            not Path(read("results/main.json")["database"]).stat().st_size
            or not Path("results/main-chunks.json").is_file()
        ):
            raise Problem(category)
        category = "corpus"
        for d in documents().values():
            if not Path(d["path"]).is_file():
                raise Problem(category)
            if deep:
                source(d)
        category = "setup"
        for ext in ("fts", "vss"):
            if not (
                ROOT
                / ".cache/.duckdb/extensions/v1.4.4/windows_amd64"
                / (ext + ".duckdb_extension")
            ).is_file():
                raise Problem(category)
    except (ImportError, OSError, ValueError, KeyError, RuntimeError) as e:
        raise Problem(category) from e


def project(x):
    """Only return public evidence bound to this answer, never the model proposal."""
    from phase3.proofs import documents, source, excerpt

    if x["trace"] is None:
        raise Problem({"InvalidSource": "corpus", "Error": "index"}.get(x.get("error"), "service"))
    route = x["trace"]["route"]
    documents_by_path = {d["path"]: d for d in documents().values()}
    bound = {}
    pages = {}
    parts = []
    for item in x["parts"]:
        indices = []
        for ref in item["sources"]:
            path = ref["path"]
            doc = documents_by_path.get(path)
            if not doc:
                raise Problem("corpus")
            if path not in pages:
                pages[path] = source(doc)
            rows = pages[path]
            a, b = ref["start"], ref["end"]
            truth = excerpt(doc, rows, a, b)
            if any(ref.get(k) != v for k, v in truth.items()):
                raise Problem("corpus")
            link = truth["url"]
            if link not in bound:
                start = max(1, a - 3)
                bound[link] = dict(
                    **truth,
                    number=len(bound) + 1,
                    first=start,
                    lines=[line.rstrip("\r\n") for line in rows[start - 1 : b + 3]]
                )
            indices.append(bound[link]["number"])
        parts.append(
            dict(
                **{
                    k: item[k]
                    for k in (
                        "subject",
                        "aspect",
                        "clause",
                        "kind",
                        "status",
                        "statement",
                        "request_id",
                    )
                },
                scope=item.get("scope"),
                refs=indices
            )
        )
    # Preserve the original display's scope notices and combined-use limits.
    # Keep the original ordering. A quoted sentence in the prompt is not a notice.
    lines = x["visible"].splitlines()
    notes = []
    if len(lines) > 1 and lines[1].startswith("下列文档规则仅覆盖"):
        notes.append(lines[1])
    boundary = "以上分别核对了导出选项。引文没有演示这组参数共同使用的结果。"
    if (
        boundary in lines
        and sum(
            1
            for p in x["parts"]
            if p.get("owner") == "export" and p.get("mode") == "setting" and p["status"] == "fact"
        )
        > 1
    ):
        notes.append(boundary)
    if x.get("model_error"):
        notes.append(x["visible"].splitlines()[-1])
    requests = [
        {k: r[k] for k in ("id", "clause", "context", "parts", "complete")} for r in x["requests"]
    ]
    return dict(
        route=route,
        action=x["action"],
        complete=x["complete"],
        called=x["called"],
        parts=parts,
        requests=requests,
        sources=list(bound.values()),
        notes=notes,
        visible=x["visible"],
        model_error=bool(x.get("model_error")),
    )


class Local:
    """A single worker owns the service, including the DuckDB connection."""

    def __init__(self, feedback=None):
        self.feedback = feedback or Path(
            os.environ.get("VERSIONRAG_FEEDBACK_DIR") or ROOT / "feedback-local"
        )
        self.lock = Lock()
        self.pool = ThreadPoolExecutor(max_workers=1)
        self.service = None
        self.active = None
        self.receipts = OrderedDict()

    def available(self):
        resources()

    def busy(self):
        return bool(self.active and not self.active.done())

    def initialize(self):
        self.available()
        if self.service is None:
            try:
                from phase3.qa import Service

                self.service = Service()
            except ImportError as e:
                raise Problem("setup") from e
            except Exception as e:
                raise Problem("index") from e

    def invoke(self, q, target):
        self.initialize()
        return self.service.answer(q, target_version=target)

    def execute(self, q, target):
        start = perf_counter()
        x = self.invoke(q, target)
        if x.get("error") or x.get("model_error"):
            # Check failed resources off the normal hot path.
            resources(deep=True)
        try:
            data = project(x)
        except (OSError, RuntimeError) as e:
            raise Problem("corpus") from e
        rid = secrets.token_hex(16)
        with self.lock:
            route = data["route"]
            self.receipts[rid] = dict(
                request_id=rid,
                target=target,
                version=route.get("target"),
                direction=route["kind"],
                action=data["action"],
            )
            if len(self.receipts) > 128:
                self.receipts.popitem(last=False)
        return dict(**data, id=rid, elapsed_ms=round(1000 * (perf_counter() - start)))

    def ask(self, q, target, timeout=120):
        validate(q, target)
        with self.lock:
            if self.busy():
                raise Problem("busy", 409)
            self.active = future = self.pool.submit(self.execute, q, target)
        try:
            return future.result(timeout=timeout)
        except TimeoutError as e:
            raise Problem("timeout", 504) from e

    def saved_vote(self, rid):
        try:
            return feedback.read(self.feedback, rid)
        except (OSError, ValueError, RecursionError) as e:
            raise Problem("unverified") from e

    def save(self, rid, solved, reason, note):
        if not isinstance(rid, str) or not feedback.RID.fullmatch(rid):
            raise Problem("expired", 410)
        if not feedback.valid_vote(solved, reason, note):
            raise Problem("feedback_input", 400)
        fields = dict(solved=solved, reason=reason, note=note)
        with self.lock:
            # The in-memory receipt authorizes creation only. A committed vote
            # can still be confirmed after eviction or process restart.
            pending = self.receipts.get(rid)
            existing = self.saved_vote(rid)
            if existing is None:
                if pending is None:
                    raise Problem("expired", 410)
                vote = dict(**pending, **fields)
                if not feedback.valid_record(vote, rid):
                    raise Problem("unverified")
                try:
                    feedback.publish(self.feedback / (rid + ".json"), vote)
                except FileExistsError:
                    # A different process won the race. Verify its actual bytes.
                    existing = self.saved_vote(rid)
                    if existing is None:
                        raise Problem("unverified") from None
                except (OSError, ValueError) as e:
                    raise Problem("feedback", 500) from e
                else:
                    del self.receipts[rid]
                    return dict(saved=True, id=rid)

            if pending and any(existing[k] != v for k, v in pending.items()):
                raise Problem("unverified")
            self.receipts.pop(rid, None)
            if any(existing[k] != v for k, v in fields.items()):
                raise Problem("conflict", 409)
            return dict(saved=True, id=rid, replayed=True)

    def close(self):
        def release():
            if self.service:
                self.service.engine.db.close()

        self.pool.submit(release).result()
        self.pool.shutdown()
