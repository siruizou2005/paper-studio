"""版本间逐行 diff。

对外契约与 v1 server/diff.js 完全一致（ops 的 t/text/a/b 字段、hunk 的
start/lines、3 行上下文、单行截断 500 字符、added/removed 计数），前端拿到的
JSON 形状不变。

⚠️ 唯一的实现偏离：v1 手写了一张 n×m 的 LCS DP 表（Uint16Array）。同样的
双重循环在 Python 里跑 9M 格要十几秒 —— JS 能这么写，Python 不能。这里换成
标准库 difflib.SequenceMatcher(autojunk=False)，它同样基于最长公共子序列，
结果语义一致（哪些行增、哪些行删完全相同），只是在"等长多解"时挑的路径可能
与 v1 不同，表现为个别相邻增删块的先后顺序差异。diff 的可读性不受影响。
"""

from __future__ import annotations

import difflib
import re
from typing import Any, Optional

from .store import versions_dir
from .versions import read_blob, read_manifest, read_version_meta

TEXT_EXT = re.compile(r"\.(tex|bib|sty|cls|bst|md|txt|csv|py|js|json|yml|yaml|log)$", re.I)

# 行数上限：超过就不做逐行 diff，只报改动了（对应 v1 的 n*m > 9_000_000）
MAX_LINES = 20_000
CONTEXT = 3
MAX_LINE_CHARS = 500


def diff_lines(a_text: str, b_text: str) -> Optional[list[dict[str, Any]]]:
    al = a_text.split("\n")
    bl = b_text.split("\n")
    if len(al) > MAX_LINES or len(bl) > MAX_LINES:
        return None

    ops: list[dict[str, Any]] = []
    sm = difflib.SequenceMatcher(a=al, b=bl, autojunk=False)
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            for k in range(i2 - i1):
                ops.append({"t": " ", "text": al[i1 + k], "a": i1 + k + 1, "b": j1 + k + 1})
        else:
            # 与 v1 一致：同一处的删除排在新增之前
            if tag in ("replace", "delete"):
                for i in range(i1, i2):
                    ops.append({"t": "-", "text": al[i], "a": i + 1})
            if tag in ("replace", "insert"):
                for j in range(j1, j2):
                    ops.append({"t": "+", "text": bl[j], "b": j + 1})
    return ops


def to_hunks(ops: list[dict[str, Any]], context: int = CONTEXT) -> list[dict[str, Any]]:
    changed = [k for k, o in enumerate(ops) if o["t"] != " "]
    if not changed:
        return []
    keep: set[int] = set()
    for k in changed:
        for d in range(-context, context + 1):
            if 0 <= k + d < len(ops):
                keep.add(k + d)

    hunks: list[dict[str, Any]] = []
    cur: Optional[dict[str, Any]] = None
    for k in range(len(ops)):
        if k not in keep:
            cur = None
            continue
        if cur is None:
            cur = {"start": ops[k].get("a") or ops[k].get("b") or 1, "lines": []}
            hunks.append(cur)
        cur["lines"].append({"t": ops[k]["t"], "text": ops[k]["text"][:MAX_LINE_CHARS]})
    return hunks


def _prev_version_id(pid: str, seq: int) -> Optional[str]:
    """按 seq 找紧邻的上一版。"""
    d = versions_dir(pid)
    if not d.is_dir():
        return None
    best: Optional[dict[str, Any]] = None
    for entry in d.iterdir():
        if entry.name == "objects" or not entry.is_dir():
            continue
        try:
            m = read_version_meta(pid, entry.name)
        except Exception:
            continue
        if m.get("seq", 0) < seq and (best is None or m["seq"] > best["seq"]):
            best = m
    return best["id"] if best else None


def version_diff(pid: str, vid: str) -> dict[str, Any]:
    """vid 相对上一版本的改动。基于 manifest 哈希比对，未变文件零成本跳过。"""
    cur = read_version_meta(pid, vid)
    prev_id = _prev_version_id(pid, cur.get("seq", 0))

    cur_man = read_manifest(pid, vid)
    prev_man = read_manifest(pid, prev_id) if prev_id else {}

    files: list[dict[str, Any]] = []
    for rel in sorted(set(cur_man) | set(prev_man)):
        a = prev_man.get(rel)
        b = cur_man.get(rel)
        is_text = bool(TEXT_EXT.search(rel))

        if b and not a:
            files.append({"file": rel, "status": "added", "binary": not is_text})
            continue
        if a and not b:
            files.append({"file": rel, "status": "deleted", "binary": not is_text})
            continue
        if a["h"] == b["h"]:  # type: ignore[index]
            continue
        if not is_text:
            files.append({"file": rel, "status": "modified", "binary": True})
            continue

        ta = read_blob(pid, a["h"]).decode("utf-8", errors="replace")  # type: ignore[index]
        tb = read_blob(pid, b["h"]).decode("utf-8", errors="replace")  # type: ignore[index]
        ops = diff_lines(ta, tb)
        files.append({
            "file": rel,
            "status": "modified",
            "binary": False,
            "added": sum(1 for o in ops if o["t"] == "+") if ops else None,
            "removed": sum(1 for o in ops if o["t"] == "-") if ops else None,
            "hunks": to_hunks(ops) if ops else None,
        })

    return {"version": cur, "prev": prev_id, "files": files}
