"""命令行工具：M0 数据层的验收入口，也是日常排查用的。

    paper-studio langs
    paper-studio skills [--project ID]
    paper-studio skills scan [DIR]
    paper-studio skills import DIR|ZIP [--layer user|project] [--project ID]
    paper-studio skills export NAME -o out.zip
    paper-studio presets
    paper-studio project new NAME [--preset econ-en-zh]
    paper-studio project ls
    paper-studio project show ID
    paper-studio project set ID [--companion ja] [--skill econ-write=resident] ...
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import config
from .core import presets as presets_mod
from .core import store
from .core.models import ProjectMeta
from .langs.registry import registry as lang_registry
from .skills.importer import (export_zip, import_from_dir, import_from_zip,
                              scan_external, scan_well_known)
from .skills.models import SkillMode, SkillSource
from .skills.registry import PaperSkillRegistry


def _skill_registry(project_id: str | None) -> PaperSkillRegistry:
    return PaperSkillRegistry(
        project_skills_dir=store.skills_dir(project_id) if project_id else None
    )


# ---------- 各子命令 ----------


def cmd_langs(args) -> int:
    reg = lang_registry()
    print(f"{len(reg)} 个语言档案\n")
    print(f"  {'code':10} {'engine':10} {'RTL':4} 名称")
    print("  " + "-" * 60)
    for p in reg.all():
        print(f"  {p.code:10} {p.engine:10} {'是' if p.rtl else '':4} {p.label}")
    if args.code:
        p = reg.get(args.code)
        print(f"\n--- {p.code} 详情 ---")
        print(json.dumps(p.model_dump(exclude_none=True), ensure_ascii=False, indent=2))
    return 0


def cmd_skills(args) -> int:
    reg = _skill_registry(args.project)
    infos = reg.list_all()
    if not infos:
        print("还没有任何 skill。用 `paper-studio skills scan` 看看能从哪导入。")
        return 0
    sel = store.read_meta(args.project).skills if args.project else None
    print(f"{len(infos)} 个 skill" + (f"（项目 {args.project}）" if args.project else "") + "\n")
    for i in infos:
        mode = sel.mode_of(i.name).value if sel else i.meta.default_mode.value
        shadow = f"  遮蔽:{','.join(s.value for s in i.shadowed)}" if i.shadowed else ""
        print(f"  {i.name:26} [{i.source.value:7}] {mode:9} ≈{i.approx_tokens:>6,} tok"
              f"  {'可改' if i.editable else '只读'}{shadow}")
        print(f"      {i.description[:96]}")
        if i.meta.persona or i.meta.guide:
            print(f"      persona={i.meta.persona}  guide={i.meta.guide}")
        if i.references:
            print(f"      references: {', '.join(i.references)}")
    return 0


def cmd_skills_scan(args) -> int:
    groups = {str(Path(args.dir).expanduser()): scan_external(Path(args.dir))} if args.dir \
        else scan_well_known()
    if not groups:
        print("没找到已知的 skill 目录。可以显式传路径：skills scan ~/somewhere/skills")
        return 0
    for base, cands in groups.items():
        print(f"\n{base}  —— {len(cands)} 个")
        for c in cands:
            status = "可导入" if c.importable else "有问题"
            norm = " 需归位" if c.needs_normalize else ""
            print(f"  {c.name:28} {c.instruction_chars:>7,}字 {c.total_bytes/1024:>8,.0f}KB "
                  f"{status}{norm}")
            for p in c.problems:
                print(f"      ⚠ {p}")
    return 0


def cmd_skills_import(args) -> int:
    src = Path(args.path).expanduser()
    source = SkillSource(args.layer)
    pdir = store.skills_dir(args.project) if args.project else None
    if src.is_file() and src.suffix.lower() == ".zip":
        dst = import_from_zip(src.read_bytes(), source=source,
                              project_skills_dir=pdir, overwrite=args.force)
    else:
        dst = import_from_dir(src, source=source,
                              project_skills_dir=pdir, overwrite=args.force)
    print(f"✅ 已导入 {dst.name} → {dst}")
    return 0


def cmd_skills_export(args) -> int:
    reg = _skill_registry(args.project)
    data = export_zip(reg.dir_of(args.name))
    out = Path(args.out or f"{args.name}.zip")
    out.write_bytes(data)
    print(f"✅ {args.name} → {out}  ({len(data):,} B)")
    return 0


def cmd_presets(args) -> int:
    for p in presets_mod.all_presets():
        comp = "+".join(p.languages.companions) or "无"
        sk = ", ".join(p.skills.resident + p.skills.on_demand) or "不启用"
        print(f"  {p.name:14} {p.label}")
        print(f"    正文={p.languages.paper}  对照版={comp}  skill={sk}")
        if p.description:
            print(f"    {p.description}")
    return 0


def cmd_project_new(args) -> int:
    defaults = ProjectMeta(id="tmp", name=args.name)
    if args.preset:
        presets_mod.get(args.preset).apply_to(defaults)
    meta = store.create_project(args.name, defaults=defaults)
    print(f"✅ 已创建 {meta.id}")
    print(f"   目录 {store.project_dir(meta.id)}")
    print(f"   正文={meta.languages.paper} 对照版={meta.languages.companions or '无'}")
    print(f"   skill 常驻={meta.skills.resident or '无'} 按需={meta.skills.on_demand or '无'}")
    return 0


def cmd_project_ls(args) -> int:
    rows = store.list_projects()
    if not rows:
        print("还没有项目。paper-studio project new \"My Paper\"")
        return 0
    for m in rows:
        comp = "+".join(m.languages.companions) or "-"
        print(f"  {m.id:44} {m.name[:28]:30} {m.languages.paper}→{comp:10} v{m.version_seq}")
    return 0


def cmd_project_show(args) -> int:
    meta = store.read_meta(args.id)
    print(json.dumps(meta.model_dump(by_alias=True), ensure_ascii=False, indent=2))
    return 0


def cmd_project_set(args) -> int:
    meta = store.read_meta(args.id)
    langs = lang_registry()

    if args.paper_lang:
        langs.get(args.paper_lang)  # 不存在会抛
        meta.languages.paper = args.paper_lang
    for code in args.companion or []:
        langs.get(code)
        if code not in meta.languages.companions:
            meta.languages.companions.append(code)
    for code in args.drop_companion or []:
        meta.languages.companions = [c for c in meta.languages.companions if c != code]
    if args.chat_lang:
        meta.languages.chat = args.chat_lang

    reg = _skill_registry(args.id)
    for spec in args.skill or []:
        name, _, mode = spec.partition("=")
        reg.dir_of(name)  # 不存在会抛
        sel = meta.skills.selection_for("write")
        sel.set_mode(name, SkillMode(mode or "on_demand"))
        meta.skills.resident, meta.skills.on_demand = sel.resident, sel.on_demand

    if args.model:
        meta.model.id = args.model

    store.write_meta(meta)
    print(f"✅ {meta.id} 已更新")
    return cmd_project_show(args)


def main(argv: list[str] | None = None) -> int:
    config.ensure_dirs()
    ap = argparse.ArgumentParser(prog="paper-studio", description="论文写作工作台 —— 数据层工具")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("langs", help="列出语言档案")
    p.add_argument("code", nargs="?", help="给出 code 时打印该语言的完整档案")
    p.set_defaults(fn=cmd_langs)

    p = sub.add_parser("skills", help="列出 / 扫描 / 导入 / 导出 skill")
    p.add_argument("--project", help="带上项目 id 才能看到项目层 skill 与当前档位")
    ssub = p.add_subparsers(dest="sub")
    p.set_defaults(fn=cmd_skills)

    q = ssub.add_parser("scan", help="扫描外部 skill 目录")
    q.add_argument("dir", nargs="?")
    q.set_defaults(fn=cmd_skills_scan)

    q = ssub.add_parser("import", help="从目录或 zip 导入")
    q.add_argument("path")
    q.add_argument("--layer", choices=["user", "project", "builtin"], default="user")
    q.add_argument("--project")
    q.add_argument("--force", action="store_true", help="覆盖同名")
    q.set_defaults(fn=cmd_skills_import)

    q = ssub.add_parser("export", help="导出成 zip")
    q.add_argument("name")
    q.add_argument("-o", "--out")
    q.add_argument("--project")
    q.set_defaults(fn=cmd_skills_export)

    p = sub.add_parser("presets", help="列出预设")
    p.set_defaults(fn=cmd_presets)

    p = sub.add_parser("project", help="项目配置")
    psub = p.add_subparsers(dest="sub", required=True)

    q = psub.add_parser("new"); q.add_argument("name"); q.add_argument("--preset")
    q.set_defaults(fn=cmd_project_new)
    q = psub.add_parser("ls"); q.set_defaults(fn=cmd_project_ls)
    q = psub.add_parser("show"); q.add_argument("id"); q.set_defaults(fn=cmd_project_show)
    q = psub.add_parser("set")
    q.add_argument("id")
    q.add_argument("--paper-lang")
    q.add_argument("--companion", action="append", help="可重复，加对照版语言")
    q.add_argument("--drop-companion", action="append")
    q.add_argument("--chat-lang")
    q.add_argument("--skill", action="append", metavar="NAME=off|on_demand|resident")
    q.add_argument("--model")
    q.set_defaults(fn=cmd_project_set)

    args = ap.parse_args(argv)
    try:
        return args.fn(args)
    except (store.HttpError, KeyError, ValueError, FileNotFoundError,
            FileExistsError, PermissionError) as e:
        print(f"✗ {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
