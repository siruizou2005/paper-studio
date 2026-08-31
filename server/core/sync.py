"""双语滚动同步：两份 .tex 的结构锚点 → 两份 PDF 的 (page, y) 锚点对。

直译自 v1 server/sync.js，锚点提取规则和单调过滤逐条保留。
唯一泛化：v1 写死 en↔zh，这里是 main ↔ 任意一个对照版语言。
前端在锚点之间做分段线性插值。
"""

from __future__ import annotations

import re
import subprocess
import threading
from pathlib import Path
from typing import Any, Optional

from .compile import MAIN_VARIANT, companion_tex, current_pdf_path
from .store import build_dir, files_dir, find_main_tex

_cache: dict[str, dict[str, Any]] = {}
_cache_guard = threading.Lock()

_LABEL = re.compile(r"\\label\{([^}]+)\}")
_SECTION = re.compile(r"\\(section|subsection|subsubsection|paragraph)\*?\{")
_ENV = re.compile(
    r"\\begin\{(table|figure|proposition|theorem|equation|align|itemize|enumerate|abstract)\b"
)


def extract_anchors(src: str) -> list[dict[str, Any]]:
    """结构锚点：\\label 用名字，其余按"第 n 个"计数 —— 两份文件天然一一对应。"""
    out: list[dict[str, Any]] = []
    counters: dict[str, int] = {}

    def bump(k: str) -> int:
        counters[k] = counters.get(k, 0) + 1
        return counters[k]

    for i, l in enumerate(src.split("\n")):
        line = i + 1
        m = _LABEL.search(l)
        if m:
            out.append({"key": f"label:{m.group(1)}", "line": line})
            continue
        m = _SECTION.search(l)
        if m:
            out.append({"key": f"{m.group(1)}:{bump(m.group(1))}", "line": line})
            continue
        m = _ENV.search(l)
        if m:
            out.append({"key": f"{m.group(1)}:{bump(m.group(1))}", "line": line})
            continue
        if "\\maketitle" in l:
            out.append({"key": "maketitle", "line": line})
        elif "\\bibliography{" in l:
            out.append({"key": "bib", "line": line})
        elif "\\end{document}" in l:
            out.append({"key": "end", "line": line})
    return out


def _synctex_view(build_root: Path, tex_abs: Path, pdf_abs: Path,
                  line: int) -> Optional[dict[str, Any]]:
    try:
        r = subprocess.run(
            ["synctex", "view", "-i", f"{line}:1:{tex_abs}", "-o", str(pdf_abs)],
            cwd=build_root, capture_output=True, text=True, timeout=8, errors="replace",
        )
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return None
    page = re.search(r"^Page:(\d+)", r.stdout, re.M)
    y = re.search(r"^y:([\d.]+)", r.stdout, re.M)
    if not page or not y:
        return None
    return {"page": int(page.group(1)), "y": float(y.group(1))}


def scroll_sync_map(pid: str, companion: str) -> dict[str, Any]:
    """主文件与某个对照版之间的滚动锚点对。"""
    main_tex = find_main_tex(pid)
    comp_tex = companion_tex(main_tex, companion)

    main_pdf = current_pdf_path(pid, main_tex, MAIN_VARIANT)
    comp_pdf = current_pdf_path(pid, main_tex, companion)
    main_src = files_dir(pid) / main_tex
    comp_src = files_dir(pid) / comp_tex
    if not all(p.exists() for p in (main_pdf, comp_pdf, main_src, comp_src)):
        return {"anchors": []}

    key = f"{pid}:{companion}"
    stamp = f"{main_pdf.stat().st_mtime}:{comp_pdf.stat().st_mtime}"
    with _cache_guard:
        hit = _cache.get(key)
        if hit and hit["stamp"] == stamp:
            return {"anchors": hit["anchors"], "cached": True}

    a_map = {a["key"]: a["line"] for a in
             extract_anchors(main_src.read_text(encoding="utf-8", errors="replace"))}
    b_map = {a["key"]: a["line"] for a in
             extract_anchors(comp_src.read_text(encoding="utf-8", errors="replace"))}
    pairs = sorted(
        ({"key": k, "a": ln, "b": b_map[k]} for k, ln in a_map.items() if k in b_map),
        key=lambda p: p["a"],
    )

    a_build = build_dir(pid) / MAIN_VARIANT
    b_build = build_dir(pid) / companion
    anchors: list[dict[str, Any]] = []
    for p in pairs:
        a = _synctex_view(a_build, a_build / main_tex, main_pdf, p["a"])
        b = _synctex_view(b_build, b_build / comp_tex, comp_pdf, p["b"])
        if a and b:
            anchors.append({"key": p["key"], "main": a, "companion": b})

    # 只保留双侧都单调递增的锚点，避免插值来回跳
    def scalar(x: dict[str, Any]) -> float:
        return x["page"] * 100000 + x["y"]

    monotonic: list[dict[str, Any]] = []
    for a in anchors:
        last = monotonic[-1] if monotonic else None
        if last is None or (scalar(a["main"]) > scalar(last["main"])
                            and scalar(a["companion"]) > scalar(last["companion"])):
            monotonic.append(a)

    with _cache_guard:
        _cache[key] = {"stamp": stamp, "anchors": monotonic}
    return {"anchors": monotonic}
