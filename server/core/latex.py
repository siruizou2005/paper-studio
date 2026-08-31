"""LaTeX 源码操作：宏包增删、preamble 注入、宏定义提取。

替代 v1 的两处硬编码：
  - agent.js:490 用提示词让模型"自己看着办"地加 ctex、处理 T1 fontenc 冲突
  - macros.js 用手写括号配对扫 \\newcommand 喂给 KaTeX

现在包冲突处理是确定性的代码而不是提示词，语言档案说要删哪些包就删哪些。

注释处理：匹配前先把每行未转义 % 之后的内容遮蔽掉，避免误改注释里的
\\usepackage；但改写始终作用在原文上，注释原样保留。
"""

from __future__ import annotations

import re
from typing import Iterable, Optional

from ..langs.models import LanguageProfile

PKG_RE = re.compile(r"\\(usepackage|RequirePackage)\s*(\[[^\]]*\])?\s*\{([^}]*)\}")
BEGIN_DOC_RE = re.compile(r"\\begin\s*\{document\}")
DOCUMENTCLASS_RE = re.compile(r"\\documentclass\s*(\[[^\]]*\])?\s*\{([^}]*)\}")


def _mask_comments(text: str) -> str:
    """把注释内容换成等长空格，位置偏移保持不变，方便用同一套 span 回改原文。"""
    out = []
    for line in text.split("\n"):
        i = 0
        cut = None
        while i < len(line):
            if line[i] == "\\":
                i += 2
                continue
            if line[i] == "%":
                cut = i
                break
            i += 1
        out.append(line if cut is None else line[:cut] + " " * (len(line) - cut))
    return "\n".join(out)


def split_preamble(tex: str) -> tuple[str, str]:
    """(preamble, 从 \\begin{document} 开始的剩余部分)。没有 document 环境就整篇当 preamble。"""
    m = BEGIN_DOC_RE.search(_mask_comments(tex))
    if not m:
        return tex, ""
    return tex[: m.start()], tex[m.start():]


def list_packages(tex: str) -> list[tuple[str, Optional[str]]]:
    """[(包名, 选项)]，忽略注释里的。"""
    out: list[tuple[str, Optional[str]]] = []
    for m in PKG_RE.finditer(_mask_comments(tex)):
        opts = m.group(2)
        for name in m.group(3).split(","):
            name = name.strip()
            if name:
                out.append((name, opts[1:-1] if opts else None))
    return out


def has_package(tex: str, name: str) -> bool:
    return any(n == name for n, _ in list_packages(tex))


def remove_packages(tex: str, names: Iterable[str]) -> str:
    """删掉指定宏包。\\usepackage{a,b} 只删其中一个时保留另一个；全删则整条语句消失。"""
    drop = {n.strip() for n in names if n and n.strip()}
    if not drop:
        return tex

    masked = _mask_comments(tex)
    edits: list[tuple[int, int, str]] = []
    for m in PKG_RE.finditer(masked):
        listed = [p.strip() for p in m.group(3).split(",")]
        kept = [p for p in listed if p not in drop]
        if len(kept) == len(listed):
            continue
        if kept:
            opts = m.group(2) or ""
            edits.append((m.start(), m.end(), f"\\{m.group(1)}{opts}{{{','.join(kept)}}}"))
        else:
            # 整条删掉，顺带吃掉它独占的那一行（含换行）
            start, end = m.start(), m.end()
            line_start = tex.rfind("\n", 0, start) + 1
            if tex[line_start:start].strip() == "":
                start = line_start
                nl = tex.find("\n", end)
                end = nl + 1 if nl != -1 else len(tex)
            edits.append((start, end, ""))

    for start, end, repl in reversed(edits):
        tex = tex[:start] + repl + tex[end:]
    return tex


def inject_preamble(tex: str, lines: list[str], *, before: Iterable[str] = ()) -> str:
    """把若干行插进 preamble。

    位置规则：优先插在 before 里列出的第一个宏包之前（ctex 必须早于 hyperref，
    否则 PDF 书签乱码）；这些包都不在时，插在 \\begin{document} 之前；
    连 document 环境都没有就插在 \\documentclass 之后。
    """
    lines = [ln for ln in lines if ln.strip() and ln.strip() not in tex]
    if not lines:
        return tex

    block = "\n".join(lines) + "\n"
    masked = _mask_comments(tex)
    targets = {n.strip() for n in before if n and n.strip()}

    anchor: Optional[int] = None
    if targets:
        for m in PKG_RE.finditer(masked):
            listed = {p.strip() for p in m.group(3).split(",")}
            if listed & targets:
                anchor = tex.rfind("\n", 0, m.start()) + 1
                break

    if anchor is None:
        m = BEGIN_DOC_RE.search(masked)
        if m:
            anchor = tex.rfind("\n", 0, m.start()) + 1
        else:
            dc = DOCUMENTCLASS_RE.search(masked)
            if dc is None:
                return block + tex
            nl = tex.find("\n", dc.end())
            anchor = nl + 1 if nl != -1 else len(tex)

    return tex[:anchor] + block + tex[anchor:]


def prepare_for_language(tex: str, profile: LanguageProfile) -> str:
    """把一份 .tex 调整成能用该语言档案的引擎编译的形态。

    翻译对照版时先跑这个，模型只管译内容，preamble 的引擎适配由代码保证。
    """
    out = remove_packages(tex, profile.remove_packages)
    return inject_preamble(out, profile.preamble, before=profile.insert_before)


# ---------- 宏定义提取（喂给聊天面板的 KaTeX） ----------

_MACRO_DEF = re.compile(
    r"\\(newcommand|renewcommand|providecommand)\s*\*?\s*"
    r"(?:\{\s*\\([A-Za-z@]+)\s*\}|\\([A-Za-z@]+))"
    r"\s*(?:\[(\d+)\])?"
)
_MATH_OP = re.compile(r"\\DeclareMathOperator\s*\*?\s*\{\s*\\([A-Za-z@]+)\s*\}\s*\{")


def _braced(s: str, open_idx: int) -> Optional[tuple[str, int]]:
    """从 s[open_idx] == '{' 开始做括号配对，返回 (内容, 结束位置)。"""
    if open_idx >= len(s) or s[open_idx] != "{":
        return None
    depth = 0
    i = open_idx
    while i < len(s):
        c = s[i]
        if c == "\\":
            i += 2
            continue
        if c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                return s[open_idx + 1: i], i + 1
        i += 1
    return None


def extract_macros(tex: str) -> dict[str, str]:
    """抽出自定义记号宏，返回 KaTeX 的 macros 映射 {"\\re": "..."}。

    论文自己 \\newcommand 了 \\re、\\pai 这类记号，agent 引用正文时会照写
    P_{\\re}(s)，KaTeX 不认识就显示成一串生的 \\re。
    """
    macros: dict[str, str] = {}
    preamble, _ = split_preamble(tex)
    masked = _mask_comments(preamble)

    for m in _MACRO_DEF.finditer(masked):
        name = m.group(2) or m.group(3)
        nargs = m.group(4)
        body = _braced(preamble, _skip_ws(masked, m.end()))
        if body is None:
            continue
        macros[f"\\{name}"] = body[0]
        if nargs:  # KaTeX 用 #1 #2，与 LaTeX 一致，原样传即可
            pass

    for m in _MATH_OP.finditer(masked):
        body = _braced(preamble, m.end() - 1)
        if body is not None:
            macros[f"\\{m.group(1)}"] = f"\\operatorname{{{body[0]}}}"

    return macros


def _skip_ws(s: str, i: int) -> int:
    while i < len(s) and s[i] in " \t\n":
        i += 1
    return i
