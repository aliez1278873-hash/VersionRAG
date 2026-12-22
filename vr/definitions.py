"""Extract only literal definitions, never arbitrary identifier mentions."""

import re
from vr.ask import validate


def definitions(contexts, version, names):
    items = {}
    for c in contexts:
        if c["version"] != version or c["content_type"] == "migration":
            continue
        lines = c["body"].splitlines()
        for i, line in enumerate(lines):
            match = re.match(r"^(?:## |\* |\- )?(?:\*\*)?\[?`([\w_]+)(?:\(\))?`", line)
            if not match or match[1] not in names or match[1] in items:
                continue
            n = match[1]
            end = i + 1
            if line.startswith("## "):
                if (
                    "errors/" not in c["path"]
                    or i + 2 >= len(lines)
                    or not lines[i + 2].startswith("This error")
                ):
                    continue
                end = i + 3
            elif line.startswith(("* ", "- ")):
                if ":" not in line:
                    continue
                while end < len(lines) and lines[end].startswith("  ") and end < i + 4:
                    end += 1
            elif end < len(lines) and lines[end].startswith(": "):
                end += 1
            else:
                continue
            a, b = c["start"] + i, c["start"] + end - 1
            item = dict(
                chunk=c["chunk_id"],
                quote="\n".join(lines[i:end]).strip(),
                tag=c["tag"],
                section=c["heading_path"],
                start=a,
                end=b,
                url=c["source_url"].split("#")[0] + f"#L{a}-L{b}",
            )
            if validate(item, contexts, version):
                items[n] = item
    return list(items.values()) if items.keys() == names else []
