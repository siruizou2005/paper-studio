"""引用真实性审计。

v1 只有提示词约定：「\\cite 之前必须先用 get_bibtex 取回条目，严禁手写」。
约定挡不住模型偶尔的自作主张，所以 v2 加一道运行期核对：

  回合开始  记下 .bib 里已有的条目 key
  回合中    get_bibtex 每返回一条就登记进 CitationLedger
  回合结束  扫 .bib，凡是新增却不在 ledger 里的条目 —— 就是凭空写出来的

这样「不许编造引用」从写作纪律变成了可核查的约束。
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Iterable

import bibtexparser

ENTRY_KEY = re.compile(r"@(\w+)\s*\{\s*([^,\s]+)\s*,")
NON_ENTRY = {"comment", "preamble", "string"}


def bib_files(files_dir: Path) -> list[Path]:
    return sorted(p for p in files_dir.rglob("*.bib") if p.is_file())


def entry_keys(text: str) -> set[str]:
    return {m.group(2) for m in ENTRY_KEY.finditer(text)
            if m.group(1).lower() not in NON_ENTRY}


def snapshot_keys(files_dir: Path) -> set[str]:
    keys: set[str] = set()
    for p in bib_files(files_dir):
        keys |= entry_keys(p.read_text(encoding="utf-8", errors="replace"))
    return keys


def audit(files_dir: Path, *, before: set[str], fetched: set[str]) -> list[dict[str, Any]]:
    """返回本回合新增、但没经过 get_bibtex 的条目。"""
    out: list[dict[str, Any]] = []
    for p in bib_files(files_dir):
        text = p.read_text(encoding="utf-8", errors="replace")
        for key in sorted(entry_keys(text) - before - fetched):
            out.append({"file": p.name, "key": key})
    return out


def parse_entries(text: str) -> list[dict[str, Any]]:
    try:
        return bibtexparser.loads(text).entries
    except Exception:
        return []


def missing_fields(entry: dict[str, Any]) -> list[str]:
    required = {
        "article": ["author", "title", "journal", "year"],
        "inproceedings": ["author", "title", "booktitle", "year"],
        "book": ["author", "title", "publisher", "year"],
    }.get((entry.get("ENTRYTYPE") or "").lower(), ["author", "title", "year"])
    return [f for f in required if not entry.get(f)]


def cited_keys(tex: str) -> set[str]:
    """正文里 \\cite 系列命令引用了哪些 key。"""
    out: set[str] = set()
    for m in re.finditer(r"\\[Cc]ite[a-zA-Z]*\s*(?:\[[^\]]*\]\s*)*\{([^}]*)\}", tex):
        out |= {k.strip() for k in m.group(1).split(",") if k.strip()}
    return out


def dangling_citations(tex: str, bib_keys: Iterable[str]) -> list[str]:
    """引用了但 .bib 里没有的 key —— 编译时会变成 [?]。"""
    return sorted(cited_keys(tex) - set(bib_keys))
