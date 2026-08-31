"""系统提示的组装。

替代 v1 的两处硬编码：
  agent.js:151-177  systemAppend()：中文写死，只认「中文对照版」一种情况
  agent.js:47-75    SKILL_SETS：persona / guide / terms 是源码里的字符串常量

现在这三样都来自数据：persona / guide 来自 skill 的 frontmatter.metadata，
语言相关的说法来自语言档案。加一个学科或一种语言都不用碰这个文件。

「常驻」档位的 skill 正文在这里直接拼进系统提示 —— ADK 的 SkillToolset 只提供
「按需」（进 list_skills 让模型自己决定 load），但有些规范不能赌模型想起来。
"""

from __future__ import annotations

import os

from typing import Iterable, Optional

from ..core.models import CHAT_LANG_AUTO, Mode, ProjectMeta
from ..langs.models import LanguageProfile
from ..langs.registry import registry as lang_registry
from ..skills.models import SkillInfo

# 联网检索的使用纪律。核心一条：引用必须来自 get_bibtex，不许手写题录。
# 分析用的解释器：跟应用自己的 venv 分开，装坏了不影响服务。
# 环境变量可覆盖（本地开发时通常就是 sys.executable）。
ANALYSIS_PY = os.environ.get("PAPER_ANALYSIS_PYTHON") or "/opt/paper-studio/analysis-venv/bin/python"

RESEARCH_RULES = """\
查资料与引用：
- 找文献用 search_semantic_scholar（全学科）、search_arxiv（预印本）、
  paper_details（顺着引文网络找）。
- 任何 \\cite 之前，必须先用 get_bibtex 把条目取回来写进 .bib。严禁凭记忆手写
  bibtex 或编造作者、年份、期刊 —— 拿不到条目就如实说拿不到。
- 转述别人的结论时说明出处；不确定的事去查，不要猜。"""


def _lang(code: str) -> Optional[LanguageProfile]:
    return lang_registry().get_or_none(code)


def _lang_name(code: str) -> str:
    p = _lang(code)
    return p.label if p else code


def chat_language_rule(meta: ProjectMeta) -> str:
    if meta.languages.chat == CHAT_LANG_AUTO:
        return "回复语言跟随用户提问所用的语言。"
    return f"一律用{_lang_name(meta.languages.chat)}回复。"


def persona_of(skills: Iterable[SkillInfo]) -> str:
    for s in skills:
        if s.meta.persona:
            return s.meta.persona
    return "论文写作助手"


def guides_of(skills: Iterable[SkillInfo]) -> str:
    """各 skill 的一句话规范。便宜，所以只要 skill 启用了就always放进来 ——
    既提醒模型这套规范存在，又不用付常驻正文的 token。"""
    lines = [f"- {s.name}：{s.meta.guide}" for s in skills if s.meta.guide]
    if not lines:
        return ""
    return "\n\n启用中的写作规范（完整规范用 load_skill 读取）：\n" + "\n".join(lines)


def resident_block(skills: Iterable[SkillInfo], bodies: dict[str, str]) -> str:
    """常驻 skill 的正文，原样拼进系统提示。"""
    parts = []
    for s in skills:
        body = bodies.get(s.name)
        if body:
            parts.append(f"<writing_standard name=\"{s.name}\">\n{body}\n</writing_standard>")
    if not parts:
        return ""
    return (
        "\n\n以下写作规范在本项目中始终生效，写作和修改必须遵循：\n\n"
        + "\n\n".join(parts)
    )


def _language_section(meta: ProjectMeta, main_tex: str,
                      companions: list[tuple[str, str]]) -> str:
    paper = _lang(meta.languages.paper)
    lines = [f"论文正文语言：{_lang_name(meta.languages.paper)}（主文件 {main_tex}）"]
    if paper and paper.term_policy:
        lines.append(f"术语约定：{paper.term_policy}")
    if companions:
        lines.append("对照版：")
        for code, tex in companions:
            p = _lang(code)
            extra = f"，用 {p.engine} 编译" if p else ""
            lines.append(f"  - {_lang_name(code)} → {tex}{extra}")
    return "\n".join(lines)


def build(
    *,
    meta: ProjectMeta,
    mode: Mode,
    main_tex: str,
    companions: list[tuple[str, str]],
    active_skills: list[SkillInfo],
    resident_bodies: dict[str, str],
    ref_dirs: list[str],
) -> str:
    persona = persona_of(active_skills)
    resident = [s for s in active_skills if s.name in resident_bodies]

    # 终端的规矩要跟实际档位一致 —— 说"每条都要确认"但其实自动放行，
    # 模型会为了省事绕开终端，白白浪费能力。
    shell_rule = {
        "ask": ("终端命令每一条都要用户在页面上点确认才会执行，所以只在真有必要时用"
                "（跑数据脚本、看大文件、批量查目录）。能用 ReadFile 解决的就别开终端。"),
        "auto": ("终端命令可以直接执行，不需要用户确认，但你仍然被沙箱限制在项目目录里。"
                 "该算就算、该查就查，不用为了省一次调用而猜答案；"
                 "但也别拿它做能用 ReadFile / EditFile 干净解决的事。"),
        "off": "本项目关闭了终端，所有事情都用文件工具完成。",
    }[meta.shell_policy]

    refs = ""
    if ref_dirs:
        refs = (
            "\n\n只读引用目录（可以 ReadFile 查阅，系统禁止写入）：\n"
            + "\n".join(f"- {d}" for d in ref_dirs)
            + "\n涉及数据、代码、实证结果的问题，去这些目录里查证；"
            "任何新文件或修改只能发生在论文项目目录里。"
        )

    common = f"""\
你是嵌入在一个论文写作工作台里的{persona}。当前工作目录就是用户的 LaTeX 论文项目。

{_language_section(meta, main_tex, companions)}

论文永远是对话的上下文：涉及论文内容时，先用 ReadFile 读相关部分再回答，别凭猜测。
{chat_language_rule(meta)}{refs}

{RESEARCH_RULES}{guides_of(active_skills)}{resident_block(resident, resident_bodies)}"""

    if mode == "ask":
        return f"""{common}

当前处于【问答模式】：你的任务是解释和讨论，不是修改文件。
- 解释论文中的概念、模型、方法、结果，讨论研究设计、相关文献与统计问题
- 引用论文原文时注明所在小节
- 本模式下不要编辑任何文件（终端命令也不可用）；如果用户的请求需要改论文，
  直接给出建议的改法，并提醒用户切换到写作模式来实际执行"""

    sync_rule = ""
    if companions:
        names = "、".join(tex for _, tex in companions)
        sync_rule = f"""
3. 双语同步：{names} 是 {main_tex} 的逐节对照版。你对任何一份的内容改动，
   都必须同步到其余各份的对应位置。保持各文件章节结构严格对应。"""
    n = 4 if companions else 3

    return f"""{common}

当前处于【写作模式】：你可以直接编辑论文文件。
1. 直接编辑 .tex 文件；保持原有 LaTeX 结构、宏定义和引用格式，不动用户没让改的部分。
2. 编辑用 EditFile（精确替换），新建整份文件才用 WriteFile。改之前先 ReadFile。{sync_rule}
{n}. 不要自己运行编译命令 —— 你修改后系统会自动编译检查，有错误会反馈给你修复；
   全部通过后才会作为一个版本推送给用户。
{n + 1}. {shell_rule}
{n + 2}. 要算数据时用 `{ANALYSIS_PY}`，里面有
   numpy / pandas / scipy / matplotlib / statsmodels。把脚本写成项目里的 .py 文件
   再执行，别用 `python -c` 塞一长串 —— 脚本留在项目里，用户能看见你算了什么，
   下次也能改了重跑。画图存成 PDF 或 PNG 放进项目目录，直接 \\includegraphics 引用。
   数字要从真实数据算出来再写进论文，不要凭印象填。
{n + 3}. 修改后简要说明改了什么、为什么；不要把改动后的全文重贴一遍。"""


def translate_prompt(*, main_tex: str, target_tex: str, profile: LanguageProfile,
                     translator_persona: str, terms: str) -> str:
    """对照版初始化。v1 把 ctex 和包冲突写死在提示词里（agent.js:490），
    v2 的引擎适配由 core/latex.py 确定性完成，这里只管翻译内容。"""
    return f"""\
请为这篇论文创建{profile.label}对照版 {target_tex}。

1. 先 ReadFile 读 {main_tex} 通读全文，然后用 WriteFile 创建 {target_tex}
   （文件长可以先写前半部分，再用 EditFile 追加后半部分，直到全文完成）。
2. preamble 原样照抄 {main_tex} 的 —— 引擎适配（{profile.engine} 所需的宏包、
   冲突包处理）由系统在你写完之后自动完成，你不要自己加 {'、'.join(profile.preamble) or '任何语言宏包'}。
3. 正文逐节完整翻译：摘要、关键词、各章节、定理命题、表格表头与表注、图注、
   脚注、致谢都要翻译；JEL 分类等分类号保留。
4. 数学公式、\\label、\\ref、\\cite/\\citet/\\citep 等命令、参考文献命令
   （\\bibliography 等）一律原样保留，不翻译人名。
5. {terms}
6. 章节结构必须与原文严格一一对应，方便日后双语同步维护。

完成后简短确认即可，不要把译文内容再输出一遍。"""


def fix_prompt(compiles: list[dict]) -> str:
    errs = []
    for c in compiles:
        label = c.get("variantLabel") or c["variant"]
        for e in c.get("errors", []):
            loc = f"{e['file']}:{e['line']} — " if e.get("file") else ""
            errs.append(f"- [{label}] {loc}{e['message']}")
    return f"""系统自动编译发现以下问题：
{chr(10).join(errs)}

请修复这些编译/排版问题。只做必要的修改，不要动其他内容；修完简短说明即可。"""
