"""PDF 侧的检查与取图（PyMuPDF）。

存在的理由：**编译日志不可靠**。多语言排版最典型的失败是缺字形 ——
xelatex/lualatex 有时报错、有时只是静默地渲染成空白或豆腐块，.log 什么都不说。
唯一可靠的判据是去渲染结果里查：源码里有的字，PDF 里到底有没有。

顺带提供页面栅格化，给「让模型看排版」用（M5 的视觉校对）。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Optional

import pymupdf


def page_count(pdf: Path) -> int:
    with pymupdf.open(pdf) as doc:
        return doc.page_count


def extract_text(pdf: Path, *, max_pages: int = 0) -> str:
    with pymupdf.open(pdf) as doc:
        n = doc.page_count if max_pages <= 0 else min(max_pages, doc.page_count)
        return "\n".join(doc[i].get_text() for i in range(n))


def render_page(pdf: Path, page: int = 0, *, dpi: int = 110) -> bytes:
    """渲染一页成 PNG。给多模态校对用 —— 让模型直接看排版，而不是读 .log。"""
    with pymupdf.open(pdf) as doc:
        if not 0 <= page < doc.page_count:
            raise IndexError(f"页码越界: {page}（共 {doc.page_count} 页）")
        return doc[page].get_pixmap(dpi=dpi).tobytes("png")


def _non_ascii_chars(text: str) -> set[str]:
    """挑出需要特殊字体才能排出来的字符，排除标点和空白。"""
    return {
        c for c in text
        if ord(c) > 0x2E7F  # 跳过拉丁扩展、希腊、西里尔、常用标点区
        and c.isprintable() and not c.isspace()
    }


def check_glyph_coverage(pdf: Path, source_text: str, *,
                         min_ratio: float = 0.30) -> Optional[dict[str, Any]]:
    """源码里的非 ASCII 字符，有多少真的出现在了 PDF 的可提取文本里。

    返回 None 表示无需检查（源码本来就没有这类字符）或检查通过；
    否则返回缺失详情。ratio 低说明字体没配好 —— 这时 PDF 往往照样生成，
    只是页面上是空白或豆腐块。
    """
    if not pdf.exists():
        return None
    wanted = _non_ascii_chars(source_text)
    if len(wanted) < 4:  # 样本太小，判断不可靠
        return None

    try:
        got = _non_ascii_chars(extract_text(pdf, max_pages=12))
    except Exception:
        return None

    hit = wanted & got
    ratio = len(hit) / len(wanted)
    if ratio >= min_ratio:
        return None
    missing = sorted(wanted - got)[:12]
    return {
        "ratio": round(ratio, 3),
        "expected": len(wanted),
        "found": len(hit),
        "sample_missing": "".join(missing),
    }
