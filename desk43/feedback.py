"""One anonymous vote per local request. The file itself is the durable receipt."""

import json
import os
from pathlib import Path
import re
import stat
import tempfile

RID = re.compile("[0-9a-f]{32}")
VERSIONS = (None, "1.10.15", "2.10.6")
REASONS = ("结论清楚", "引文有帮助", "版本不符", "回答不完整", "证据不符", "其他")
FIELDS = {"request_id", "target", "version", "direction", "action", "solved", "reason", "note"}
ACTIONS = (
    "answer",
    "mapping",
    "partial",
    "reference",
    "out_of_scope",
    "incomplete",
    "no_evidence",
    "clarify",
    "unsupported",
    "error",
)
MAX_BYTES = 8192  # At most 400 user characters, even with JSON escapes.


def valid_vote(solved, reason, note):
    if (
        type(solved) is not bool
        or reason not in REASONS
        or not isinstance(note, str)
        or len(note) > 400
    ):
        return False
    try:
        note.encode("utf8")
        return True
    except UnicodeError:
        return False


def valid_record(record, rid):
    if not isinstance(record, dict) or record.keys() != FIELDS or record["request_id"] != rid:
        return False
    if not valid_vote(record["solved"], record["reason"], record["note"]):
        return False
    version, target, direction, action = (
        record[k] for k in ("version", "target", "direction", "action")
    )
    if target not in VERSIONS or action not in ACTIONS:
        return False
    if direction in ("unsupported", "clarify"):
        return version is None and direction == action
    if direction == "compare":
        return target is None and version is None
    if direction not in ("single", "forward", "reverse") or version not in ("1", "2"):
        return False
    if direction == "forward" and version != "2" or direction == "reverse" and version != "1":
        return False
    return target is None or target == VERSIONS[int(version)]


def unique_fields(pairs):
    record = dict(pairs)
    if len(record) != len(pairs):
        raise ValueError("duplicate field")
    return record


def plain(info):
    return not (
        stat.S_ISLNK(info.st_mode)
        or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    )


def read(directory, rid):
    """None means absent. Unreadable, linked or malformed never means absent."""
    path = directory / (rid + ".json")
    try:
        parent = directory.lstat()
        if not stat.S_ISDIR(parent.st_mode) or not plain(parent):
            raise ValueError("unsafe directory")
        info = path.lstat()
    except FileNotFoundError:
        return None
    if not plain(info) or not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise ValueError("unsafe file")
    with path.open("rb") as f:
        opened = os.fstat(f.fileno())
        if not os.path.samestat(info, opened) or opened.st_size > MAX_BYTES:
            raise ValueError("unverifiable file")
        raw = f.read(MAX_BYTES + 1)
    if len(raw) != opened.st_size:
        raise ValueError("inconsistent read")
    record = json.loads(raw.decode("utf8"), object_pairs_hook=unique_fields)
    if not valid_record(record, rid):
        raise ValueError("invalid feedback")
    return record


def check_create_access(directory):
    """Avoid tempfile's Windows name retry when an ACL denies every new file."""
    if os.name != "nt":
        return
    try:
        import ntsecuritycon
        import win32con
        import win32file
    except ImportError as exc:
        raise OSError("Windows file access check unavailable") from exc
    try:
        # Query the current token on the actual directory. No file is created.
        handle = win32file.CreateFile(
            str(directory.resolve()),
            ntsecuritycon.FILE_ADD_FILE,
            win32con.FILE_SHARE_READ | win32con.FILE_SHARE_WRITE | win32con.FILE_SHARE_DELETE,
            None,
            win32con.OPEN_EXISTING,
            win32con.FILE_FLAG_BACKUP_SEMANTICS,
            None,
        )
        handle.Close()
    except win32file.error as exc:
        raise OSError("Feedback directory unavailable") from exc


def publish(path: Path, record):
    """Publish a complete file without replacing a concurrent winner."""
    path.parent.mkdir(exist_ok=True)
    if not plain(path.parent.lstat()):
        raise ValueError("unsafe directory")
    check_create_access(path.parent)
    staged = tempfile.NamedTemporaryFile(dir=path.parent, suffix=".tmp", delete=False)
    try:
        with staged:
            staged.write(json.dumps(record, ensure_ascii=False).encode("utf8"))
            staged.flush()
            os.fsync(staged.fileno())
        if os.name == "nt":
            # Windows rename rejects an existing destination. POSIX rename replaces it.
            os.rename(staged.name, path)
        else:
            os.link(staged.name, path)
    finally:
        Path(staged.name).unlink(missing_ok=True)
