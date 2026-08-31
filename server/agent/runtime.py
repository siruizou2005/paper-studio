"""ADK 装配与回合执行。

对应 v1 server/agent.js 的 runChatTurn / runTranslateInit。

一次写作回合：
  agent 改文件 → 编译自检（主文件 + 各对照版）→ 有错带着错误列表继续修（≤3 轮）
  → 引用审计 → 通过后存为一个版本 → 事件推给前端

⚠️ 与 plan 的一处偏离：原计划用 ADK 的 LoopAgent 表达编译修复循环。实际读了
LoopAgent 的语义后改回**确定性的外部循环**：编译必须在文件一改动就发生，
而不是等模型想起来调工具；LoopAgent 的循环体是 agent，中间插不进外部编译。
折中做法是外部循环保证「改了必编、编不过必修、通过才存版本」，同时另外给
agent 一个 compile_paper 工具，让它想中途自检时也能自己编一次。
"""

from __future__ import annotations

import asyncio
import logging
from pathlib import Path
from typing import Any, Callable, Optional

from google.adk.agents import LlmAgent
from google.adk.agents.run_config import RunConfig, StreamingMode
from google.adk.runners import Runner
from google.adk.sessions import DatabaseSessionService
from google.adk.tools import FunctionTool
from google.adk.tools.environment import EnvironmentToolset
from google.adk.tools.skill_toolset import SkillToolset
from google.genai import types

from .. import config
from ..core import approvals
from ..core import bib as bib_mod
from ..core import chats as chat_store
from ..core import store
from ..core.compile import (MAIN_VARIANT, companion_tex, compile_project,
                            existing_variants)
from ..core.models import Mode, ProjectMeta, now_iso
from ..core.versions import snapshot
from ..langs.registry import registry as lang_registry
from ..skills.registry import PaperSkillRegistry
from . import prompts
from .environment import ProjectEnvironment
from .tools import papers

logger = logging.getLogger(__name__)

APP_NAME = "paper-studio"
USER_ID = "local"
MAX_FIX_ROUNDS = 3

_session_service: Optional[DatabaseSessionService] = None


def session_service() -> DatabaseSessionService:
    global _session_service
    if _session_service is None:
        config.DATA_DIR.mkdir(parents=True, exist_ok=True)
        # DatabaseSessionService 要 async 驱动，pysqlite 不行，必须 aiosqlite
        _session_service = DatabaseSessionService(
            db_url=f"sqlite+aiosqlite:///{config.DATA_DIR / 'sessions.db'}"
        )
    return _session_service


# ---------- 工具事件的展示文本（对应 v1 的 toolDetail） ----------


def tool_detail(name: str, args: dict[str, Any]) -> str:
    def cut(s: Any, n: int = 80) -> str:
        t = " ".join(str(s or "").split())
        return t[:n] + "…" if len(t) > n else t

    if name in ("ReadFile", "WriteFile", "EditFile"):
        return Path(str(args.get("path", ""))).name
    if name == "Execute":
        return cut(args.get("command"), 100)
    if name in ("load_skill", "load_skill_resource"):
        return cut(args.get("skill_name") or args.get("name") or args.get("resource_id"), 60)
    if name == "search_skills":
        return cut(args.get("query"), 60)
    if name in ("search_semantic_scholar", "search_arxiv"):
        return cut(args.get("query"), 70)
    if name == "get_bibtex":
        return cut(", ".join(args.get("ids") or []), 70)
    if name == "paper_details":
        return cut(args.get("paper_id"), 70)
    if name == "compile_paper":
        return str(args.get("variant") or "main")
    return cut(next(iter(args.values()), ""), 60) if args else ""


# ---------- 装配 ----------


def _companion_pairs(meta: ProjectMeta, main_tex: str) -> list[tuple[str, str]]:
    return [(c, companion_tex(main_tex, c)) for c in meta.languages.companions]


def build_agent(
    pid: str,
    *,
    mode: Mode,
    emit: Callable[[dict[str, Any]], None],
    run_key: str,
    instruction_override: Optional[str] = None,
) -> tuple[LlmAgent, ProjectEnvironment]:
    meta = store.read_meta(pid)
    main_tex = store.find_main_tex(pid)
    reg = PaperSkillRegistry(project_skills_dir=store.skills_dir(pid))
    selection = meta.skills.selection_for(mode)

    infos = {i.name: i for i in reg.list_all()}
    active = [infos[n] for n in selection.active if n in infos]

    # 常驻：正文直接进系统提示；按需：交给 SkillToolset 的 list_skills
    resident_bodies: dict[str, str] = {}
    for name in selection.resident:
        if name in infos:
            try:
                resident_bodies[name] = reg.load(name).instructions
            except Exception as e:
                logger.warning("常驻 skill %s 加载失败: %s", name, e)

    on_demand_skills = []
    for name in selection.on_demand:
        if name in infos:
            try:
                on_demand_skills.append(reg.load(name))
            except Exception as e:
                logger.warning("按需 skill %s 加载失败: %s", name, e)

    ref_dirs = [Path(d) for d in meta.ref_dirs if Path(d).is_dir()]
    env = ProjectEnvironment(
        project_dir=store.files_dir(pid), ref_dirs=ref_dirs,
        run_key=run_key, emit=emit,
        # 问答模式一律不给终端；写作模式看项目的 shellPolicy
        allow_shell=(mode == "write" and meta.shell_policy != "off"),
        auto_shell=(meta.shell_policy == "auto"),
    )

    # 问答模式只读：EnvironmentToolset 用 tool_filter 只留 ReadFile
    env_tools = EnvironmentToolset(
        environment=env,
        tool_filter=["ReadFile"] if mode == "ask" else None,
    )

    tools: list[Any] = [env_tools]
    # list_skills 只列显式传入的 skills=；registry 支撑 search_skills 与兜底加载
    if on_demand_skills or True:
        tools.append(SkillToolset(skills=on_demand_skills, registry=reg))
    tools += [FunctionTool(f) for f in papers.PAPER_FUNCTIONS]

    if mode == "write":
        def compile_paper(variant: str = "main") -> dict:
            """编译论文并返回错误列表。想中途自检排版时用；不用也可以 ——
            你改完之后系统会自动编译。variant 传 main 或对照版语言 code。"""
            r = compile_project(pid, variant)
            return {"ok": r["ok"], "pdf": r["pdf"],
                    "errors": [i["message"] for i in r["issues"] if i["kind"] == "error"][:10]}

        tools.append(FunctionTool(compile_paper))

    instruction = instruction_override or prompts.build(
        meta=meta, mode=mode, main_tex=main_tex,
        companions=_companion_pairs(meta, main_tex),
        active_skills=active, resident_bodies=resident_bodies,
        ref_dirs=[str(d) for d in ref_dirs],
    )

    agent = LlmAgent(
        name="paper_studio",
        model=meta.model.id or config.DEFAULT_MODEL,
        instruction=instruction,
        tools=tools,
    )
    return agent, env


# ---------- 跑一轮 ----------


async def _stream(runner: Runner, session_id: str, prompt_text: str,
                  emit: Callable[[dict[str, Any]], None],
                  blocks: Optional[list[dict[str, Any]]]) -> None:
    """把 ADK 的事件流转成前端的 SSE 事件。

    ⚠️ ADK 在 SSE 模式下对同一段内容会发两次：若干个 partial=True 的增量事件，
    外加一个 partial=False 的完整聚合事件（function_call 只在后者里）。
    两种都当 delta 转发的话，前端会看到内容重复一遍 —— 所以：
      partial=True   → 只转发文本增量
      partial=False  → 只取 function_call，文本仅用来补齐没流出去的尾巴
    """
    msg = types.Content(role="user", parts=[types.Part(text=prompt_text)])
    cfg = RunConfig(streaming_mode=StreamingMode.SSE)
    streamed: list[str] = []

    async for ev in runner.run_async(user_id=USER_ID, session_id=session_id,
                                     new_message=msg, run_config=cfg):
        partial = bool(getattr(ev, "partial", False))
        for part in (getattr(getattr(ev, "content", None), "parts", None) or []):
            text = getattr(part, "text", None)
            if text:
                if partial:
                    emit({"type": "delta", "text": text})
                    streamed.append(text)
                else:
                    acc = "".join(streamed)
                    if not acc:
                        emit({"type": "delta", "text": text})
                    elif text.startswith(acc) and len(text) > len(acc):
                        emit({"type": "delta", "text": text[len(acc):]})
                    emit({"type": "block_end"})
                    if blocks is not None:
                        blocks.append({"type": "text", "text": text})
                    streamed = []
            fc = getattr(part, "function_call", None)
            if fc and not partial:
                info = {"type": "tool", "name": fc.name,
                        "detail": tool_detail(fc.name, dict(fc.args or {}))}
                emit(info)
                if blocks is not None:
                    blocks.append(info)

    if streamed:
        emit({"type": "block_end"})
        if blocks is not None:
            blocks.append({"type": "text", "text": "".join(streamed)})


async def _ensure_session(chat: dict[str, Any], pid: str) -> str:
    svc = session_service()
    sid = chat.get("sessionId")
    if sid:
        try:
            s = await svc.get_session(app_name=APP_NAME, user_id=USER_ID, session_id=sid)
            if s:
                return sid
        except Exception:
            pass
    s = await svc.create_session(app_name=APP_NAME, user_id=USER_ID,
                                 state={"projectId": pid})
    chat["sessionId"] = s.id
    return s.id


def _build_prompt(text: str, context: Optional[list[dict[str, Any]]]) -> str:
    if not context:
        return text
    quoted = []
    for c in context:
        loc = ""
        if c.get("loc"):
            l = c["loc"]
            end = f"–{l['lineEnd']}" if l.get("lineEnd") and l["lineEnd"] != l.get("line") else ""
            loc = f"，位于 {l.get('file')} 第 {l.get('line')}{end} 行附近"
        src = f"（来自{c['source']}{loc}）" if c.get("source") else ""
        quoted.append(f"【用户在论文中选中了以下内容{src}】\n{c.get('text', '')}")
    return "\n\n".join(quoted) + "\n\n" + text


async def _compile_all(pid: str, emit: Callable[[dict[str, Any]], None]) -> list[dict[str, Any]]:
    out = []
    langs = lang_registry()
    for v in existing_variants(pid):
        r = await asyncio.to_thread(compile_project, pid, v)
        p = langs.get_or_none(v)
        info = {
            "variant": v,
            "variantLabel": "原文" if v == MAIN_VARIANT else (p.label if p else v),
            "ok": r["ok"], "pdf": r["pdf"],
            "errors": [i for i in r["issues"] if i["kind"] == "error"][:10],
            "warnings": sum(1 for i in r["issues"] if i["kind"] == "warning"),
        }
        out.append(info)
        emit({"type": "compile", "compile": info})
    return out


async def run_chat_turn(pid: str, chat_id: str, payload: dict[str, Any],
                        emit: Callable[[dict[str, Any]], None]) -> None:
    chat = chat_store.load_chat(pid, chat_id)
    text = str(payload.get("text") or "")
    context = payload.get("context") or []
    mode: Mode = "ask" if payload.get("mode") == "ask" else "write"
    run_key = f"{pid}:{chat_id}"

    chat["messages"].append({"role": "user", "text": text, "context": context,
                             "mode": mode, "at": now_iso()})
    if chat.get("title") == "新对话" and text:
        chat["title"] = text[:40]
    chat_store.save_chat(pid, chat)

    files = store.files_dir(pid)
    digest_before = store.tree_digest(pid)
    bib_before = bib_mod.snapshot_keys(files)
    ledger = papers.CitationLedger()
    papers.set_ledger(ledger)

    blocks: list[dict[str, Any]] = []
    started = asyncio.get_event_loop().time()
    agent, _env = build_agent(pid, mode=mode, emit=emit, run_key=run_key)
    runner = Runner(app_name=APP_NAME, agent=agent, session_service=session_service())
    session_id = await _ensure_session(chat, pid)
    emit({"type": "init", "sessionId": session_id, "mode": mode})

    subtype = "success"
    try:
        await _stream(runner, session_id, _build_prompt(text, context), emit, blocks)
    except asyncio.CancelledError:
        subtype = "aborted"
        raise
    except Exception as e:
        logger.exception("agent 回合失败")
        emit({"type": "error", "message": str(e)})
        subtype = "error"

    # ---------- 改动 → 编译自检 → 自动修复 → 存档 ----------
    version = None
    compiles: Optional[list[dict[str, Any]]] = None
    try:
        if store.tree_digest(pid) != digest_before:
            for attempt in range(1, MAX_FIX_ROUNDS + 2):
                compiles = await _compile_all(pid, emit)
                n_err = sum(len(c["errors"]) for c in compiles)
                if not n_err or attempt > MAX_FIX_ROUNDS:
                    break
                emit({"type": "autofix", "attempt": attempt, "errors": n_err})
                blocks.append({"type": "event", "kind": "autofix",
                               "text": f"编译发现 {n_err} 个问题，自动修复中（第 {attempt} 轮）…"})
                try:
                    await _stream(runner, session_id, prompts.fix_prompt(compiles), emit, blocks)
                except Exception:
                    break

            audit = bib_mod.audit(files, before=bib_before, fetched=ledger.keys)
            if audit:
                warn = ("以下 bibtex 条目不是通过 get_bibtex 取回的，可能是编造的："
                        + "、".join(f"{a['file']}:{a['key']}" for a in audit))
                emit({"type": "citation_warning", "entries": audit, "message": warn})
                blocks.append({"type": "event", "kind": "citation_warning", "text": warn})

            version = await asyncio.to_thread(
                snapshot, pid, message=text[:80], source="agent", chat_id=chat_id)
            emit({"type": "version", "version": version})
            chat["messages"].append({"role": "event", "kind": "files_changed",
                                     "version": version, "compiles": compiles, "at": now_iso()})
    except Exception as e:
        emit({"type": "error", "message": f"编译/存档失败: {e}"})
    finally:
        papers.set_ledger(None)
        # run_key 是按对话的，「本轮全部允许」必须在这里收回，
        # 否则一次放行会一直管到这个对话结束。
        approvals.untrust_run(run_key)

    duration = int((asyncio.get_event_loop().time() - started) * 1000)
    chat["messages"].append({"role": "assistant", "blocks": blocks,
                             "meta": {"durationMs": duration, "subtype": subtype},
                             "at": now_iso()})
    chat_store.save_chat(pid, chat)
    emit({"type": "done", "subtype": subtype, "durationMs": duration,
          "filesChanged": version is not None})


# ---------- 对照版初始化：翻译 → 引擎适配 → 编译自检 → 修复 → 存档 ----------


async def run_translate_init(pid: str, lang: str,
                             emit: Callable[[dict[str, Any]], None]) -> None:
    """为论文生成某种语言的对照版。

    与 v1 的关键差别：preamble 的引擎适配（注入 ctex / luatexja / polyglossia、
    摘掉冲突包）由 core/latex.py 确定性完成，不再靠提示词求模型自己处理。
    模型只负责翻译内容。
    """
    from ..core.latex import prepare_for_language

    meta = store.read_meta(pid)
    main_tex = store.find_main_tex(pid)
    profile = lang_registry().get(lang)
    target = companion_tex(main_tex, lang)
    run_key = f"{pid}:translate:{lang}"

    reg = PaperSkillRegistry(project_skills_dir=store.skills_dir(pid))
    infos = {i.name: i for i in reg.list_all()}
    sel = meta.skills.selection_for("translate")
    translator = next((infos[n].meta.translator for n in sel.active
                       if n in infos and infos[n].meta.translator), "严谨的学术译者")
    terms = next((infos[n].meta.terms for n in sel.active
                  if n in infos and infos[n].meta.terms), profile.term_policy)

    emit({"type": "init", "lang": lang, "target": target, "engine": profile.engine})

    agent, _ = build_agent(
        pid, mode="write", emit=emit, run_key=run_key,
        instruction_override=(
            f"你是一名{translator}，负责把 LaTeX 论文翻译成可编译的"
            f"{profile.label}对照版。只做翻译，不要改动原文文件。"
        ),
    )
    runner = Runner(app_name=APP_NAME, agent=agent, session_service=session_service())
    s = await session_service().create_session(app_name=APP_NAME, user_id=USER_ID,
                                               state={"projectId": pid, "translate": lang})

    try:
        await _stream(runner, s.id, prompts.translate_prompt(
            main_tex=main_tex, target_tex=target, profile=profile,
            translator_persona=translator, terms=terms), emit, None)

        # 不信 agent 的嘴，只信磁盘
        path = store.files_dir(pid) / target
        if not path.exists() or not path.read_text(encoding="utf-8", errors="replace").strip():
            raise RuntimeError(f"翻译结束但没有写出 {target}，请重试")

        # 引擎适配：确定性地注入宏包、摘掉冲突包
        src = path.read_text(encoding="utf-8")
        adapted = prepare_for_language(src, profile)
        if adapted != src:
            path.write_text(adapted, encoding="utf-8")
            emit({"type": "preamble_adapted", "engine": profile.engine,
                  "injected": profile.preamble, "removed": profile.remove_packages})

        # 登记到项目配置
        if lang not in meta.languages.companions:
            meta.languages.companions.append(lang)
            store.write_meta(meta)

        # 编译自检 + 自动修复
        for attempt in range(1, MAX_FIX_ROUNDS + 2):
            r = await asyncio.to_thread(compile_project, pid, lang)
            info = {"variant": lang, "variantLabel": profile.label, "ok": r["ok"],
                    "pdf": r["pdf"],
                    "errors": [i for i in r["issues"] if i["kind"] == "error"][:10],
                    "warnings": sum(1 for i in r["issues"] if i["kind"] == "warning")}
            emit({"type": "compile", "compile": info})
            if not info["errors"] or attempt > MAX_FIX_ROUNDS:
                break
            emit({"type": "autofix", "attempt": attempt, "errors": len(info["errors"])})
            await _stream(runner, s.id,
                          prompts.fix_prompt([info]) + f"\n（问题出在 {target}，用 {profile.engine} 编译）",
                          emit, None)

        version = await asyncio.to_thread(
            snapshot, pid, message=f"生成{profile.label}对照版 {target}", source="agent")
        emit({"type": "version", "version": version})
        emit({"type": "done", "lang": lang, "target": target})
    except asyncio.CancelledError:
        raise
    except Exception as e:
        logger.exception("翻译失败")
        emit({"type": "error", "message": str(e)})
