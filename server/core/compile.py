"""LaTeX 编译：多语言变体 + SyncTeX 反查。

直译自 v1 server/compile.js，逐条保留调出来的行为：
  - 每个 (项目, 变体) 串行编译，避免并发点击在同一 build 目录里打架
  - files/ 整树拷进 build/<variant>/，再把 sty/ 里的样式文件平铺到根
  - 有 \\bibliography / \\addbibresource 时跑三趟：engine → bibtex → engine → engine
  - *latex 出错也继续往下跑（可恢复错误照样能出 PDF），只有二进制缺失才中断
  - SyncTeX 反查时把 build 目录的路径映射回 files/，sty 平铺造成的差异用同名兜底

唯一泛化：variant 从 'main' | 'zh' 变成 'main' | <任意语言 code>，
引擎不再是三元表达式而是查语言档案。
"""

from __future__ import annotations

import re
import shutil
import subprocess
import threading
import time
from pathlib import Path
from typing import Any, Optional

from ..langs.models import LanguageProfile
from ..langs.registry import registry as lang_registry
from .pdf import check_glyph_coverage
from .store import HttpError, build_dir, files_dir, find_main_tex, read_meta

MAIN_VARIANT = "main"
STEP_TIMEOUT = 240  # 秒，与 v1 的 240_000ms 一致

_locks: dict[str, threading.Lock] = {}
_locks_guard = threading.Lock()


def _lock_for(key: str) -> threading.Lock:
    with _locks_guard:
        return _locks.setdefault(key, threading.Lock())


# ---------- 变体与文件名 ----------


def companion_tex(main_tex: str, code: str) -> str:
    """对照版文件名：main.tex + 'zh-Hans' → main.zh-Hans.tex"""
    stem = main_tex[:-4] if main_tex.endswith(".tex") else main_tex
    return f"{stem}.{code}.tex"


def tex_for_variant(main_tex: str, variant: str) -> str:
    return main_tex if variant == MAIN_VARIANT else companion_tex(main_tex, variant)


def profile_for_variant(pid: str, variant: str) -> Optional[LanguageProfile]:
    meta = read_meta(pid)
    code = meta.languages.paper if variant == MAIN_VARIANT else variant
    return lang_registry().get_or_none(code)


def engine_for_variant(pid: str, variant: str) -> str:
    """主文件用论文语言的引擎，对照版用各自语言的引擎。"""
    profile = profile_for_variant(pid, variant)
    return profile.engine if profile else "pdflatex"


def list_companions(pid: str) -> list[str]:
    """配置里声明、且 .tex 确实存在的对照版语言。"""
    meta = read_meta(pid)
    main = meta.main_tex
    base = files_dir(pid)
    return [c for c in meta.languages.companions if (base / companion_tex(main, c)).exists()]


def existing_variants(pid: str) -> list[str]:
    return [MAIN_VARIANT, *list_companions(pid)]


def current_pdf_path(pid: str, main_tex: str, variant: str = MAIN_VARIANT) -> Path:
    tex_file = tex_for_variant(main_tex, variant)
    stem = Path(tex_file).name[:-4] if tex_file.endswith(".tex") else Path(tex_file).name
    return build_dir(pid) / variant / Path(tex_file).parent / f"{stem}.pdf"


# ---------- 编译 ----------


def compile_project(pid: str, variant: str = MAIN_VARIANT) -> dict[str, Any]:
    with _lock_for(f"{pid}:{variant}"):
        return _do_compile(pid, variant)


def _do_compile(pid: str, variant: str) -> dict[str, Any]:
    started = time.time()
    main = find_main_tex(pid)
    tex_file = tex_for_variant(main, variant)
    src = files_dir(pid)

    if not (src / tex_file).exists():
        return {
            "ok": False, "pdf": False, "variant": variant, "texFile": tex_file,
            "log": f"{tex_file} 不存在",
            "issues": [{"kind": "error", "message": f"{tex_file} 不存在"}],
            "steps": [], "durationMs": 0,
        }

    out = build_dir(pid) / variant
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True, exist_ok=True)
    shutil.copytree(src, out, dirs_exist_ok=True,
                    ignore=shutil.ignore_patterns(".DS_Store", "__MACOSX"))

    # vendored 样式常放在 sty/ 里，平铺到根目录才找得到（保持原树不动）
    sty = out / "sty"
    if sty.is_dir():
        for f in sty.iterdir():
            if f.is_file():
                shutil.copy2(f, out / f.name)

    profile = profile_for_variant(pid, variant)
    engine = profile.engine if profile else "pdflatex"
    cwd = out / Path(tex_file).parent
    stem = Path(tex_file).name[:-4]
    tex_args = ["-interaction=nonstopmode", "-file-line-error", "-synctex=1", f"{stem}.tex"]

    source = (src / tex_file).read_text(encoding="utf-8", errors="ignore")
    uses_bib = bool(re.search(r"\\bibliography\{|\\addbibresource\{", source))

    steps: list[tuple[str, list[str]]] = [(engine, tex_args)]
    if uses_bib:
        steps.append(("bibtex", [stem]))
        steps.append((engine, tex_args))
    steps.append((engine, tex_args))

    step_logs: list[dict[str, Any]] = []
    for cmd, args in steps:
        try:
            r = subprocess.run([cmd, *args], cwd=cwd, capture_output=True, text=True,
                               timeout=STEP_TIMEOUT, errors="replace")
            ok = r.returncode == 0
            tail = (r.stdout or "")[-4000:] if not ok else (r.stdout or "")[-2000:]
            step_logs.append({"cmd": f"{cmd} {' '.join(args)}", "ok": ok, "tail": tail})
        except FileNotFoundError:
            return {
                "ok": False, "pdf": False, "variant": variant, "texFile": tex_file,
                "log": f"{cmd} not found — 装了 TeX Live 吗？",
                "issues": [{"kind": "error", "message": f"{cmd} 不存在，请安装 TeX Live"}],
                "steps": step_logs, "durationMs": int((time.time() - started) * 1000),
            }
        except subprocess.TimeoutExpired:
            step_logs.append({"cmd": f"{cmd} {' '.join(args)}", "ok": False,
                              "tail": f"超时（>{STEP_TIMEOUT}s）"})

    pdf_path = cwd / f"{stem}.pdf"
    has_pdf = pdf_path.exists()
    log = ""
    issues: list[dict[str, Any]] = []
    log_file = cwd / f"{stem}.log"
    if log_file.exists():
        log = log_file.read_text(encoding="utf-8", errors="replace")
        issues = extract_issues(log)

    # 字形校验：.log 报不出的缺字问题只能去渲染结果里查
    if has_pdf:
        gap = check_glyph_coverage(pdf_path, source)
        if gap:
            hint = f" {profile.fonts_hint}" if profile and profile.fonts_hint else ""
            issues.insert(0, {
                "kind": "error",
                "message": (
                    f"字体缺失：源码里 {gap['expected']} 个非 ASCII 字符只有 "
                    f"{gap['found']} 个渲染进了 PDF（{gap['ratio']:.0%}）。"
                    f"缺失示例：{gap['sample_missing']}。{hint}"
                ),
            })

    return {
        "ok": has_pdf and not any(i["kind"] == "error" for i in issues),
        "pdf": has_pdf,
        "pdfPath": str(pdf_path) if has_pdf else None,
        "variant": variant,
        "texFile": tex_file,
        "engine": engine,
        "issues": issues,
        "log": log[-20000:],
        "steps": step_logs,
        "durationMs": int((time.time() - started) * 1000),
    }


_ERR_LINE = re.compile(r"^(.+?\.tex):(\d+): (.*)")


def extract_issues(log: str) -> list[dict[str, Any]]:
    issues: list[dict[str, Any]] = []
    lines = log.split("\n")
    for i, l in enumerate(lines):
        nxt = lines[i + 1] if i + 1 < len(lines) else ""
        m = _ERR_LINE.match(l)
        if m:
            issues.append({"kind": "error", "file": m.group(1), "line": int(m.group(2)),
                           "message": f"{m.group(3)} {nxt}".strip()[:300]})
            continue
        if l.startswith("! "):
            issues.append({"kind": "error", "message": f"{l[2:]} {nxt}".strip()[:300]})
            continue
        if "Warning:" in l and not re.search(r"Font shape|infwarerr", l):
            issues.append({"kind": "warning",
                           "message": re.sub(r"^.*Warning:\s*", "", l)[:300]})
        elif l.startswith("Overfull \\hbox"):
            issues.append({"kind": "warning", "message": l[:200]})
    return issues[:100]


# ---------- SyncTeX 反查 ----------


def synctex_edit(pid: str, *, page: int, x: float, y: float,
                 variant: str = MAIN_VARIANT) -> Optional[dict[str, Any]]:
    """PDF 页面坐标（pt，原点左上）→ 源文件与行号。"""
    main = find_main_tex(pid)
    pdf = current_pdf_path(pid, main, variant)
    if not pdf.exists():
        return None
    try:
        r = subprocess.run(["synctex", "edit", "-o", f"{page}:{x}:{y}:{pdf}"],
                           capture_output=True, text=True, timeout=10, errors="replace")
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return None

    inp = re.search(r"^Input:(.+)$", r.stdout, re.M)
    line = re.search(r"^Line:(\d+)$", r.stdout, re.M)
    if not inp or not line:
        return None

    build_root = build_dir(pid) / variant
    try:
        rel = str(Path(inp.group(1).strip()).resolve().relative_to(build_root.resolve()))
    except ValueError:
        rel = Path(inp.group(1)).name
    if not (files_dir(pid) / rel).exists():
        # sty 平铺造成的路径差异等情况：尽力匹配同名文件
        rel = Path(inp.group(1)).name
        if not (files_dir(pid) / rel).exists():
            return None
    return {"file": rel, "line": int(line.group(1))}
