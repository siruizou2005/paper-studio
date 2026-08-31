"""三层 skill 注册表，实现 ADK 的 SkillRegistry 接口。

  builtin   <repo>/skills/            跟产品走，只读
  user      ~/.paper-studio/skills/   跟人走
  project   <项目>/.skills/           跟论文走，导出 ZIP 一起带

同名时上层遮蔽下层（project > user > builtin），被遮蔽的来源会记在
SkillInfo.shadowed 里，界面上要告诉用户「你现在改的是哪一份」。

把它交给 SkillToolset 的 registry= 参数，就得到了 list_skills /
search_skills / load_skill / load_skill_resource 四个工具；本类额外提供
restrict_to，用来只暴露某个项目勾选为「按需」的那些 —— 「常驻」的那些正文
会被直接拼进系统提示，不该再出现在 list_skills 里重复占 token。
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Iterable, Optional

from google.adk.skills import Frontmatter, Skill, SkillRegistry, load_skill_from_dir

from .. import config
from . import loader
from .models import SkillInfo, SkillMeta, SkillSource

logger = logging.getLogger(__name__)

# 层级从低到高，后面的遮蔽前面的
_LAYER_ORDER = (SkillSource.BUILTIN, SkillSource.USER, SkillSource.PROJECT)


class PaperSkillRegistry(SkillRegistry):
    def __init__(
        self,
        *,
        project_skills_dir: Optional[Path] = None,
        restrict_to: Optional[Iterable[str]] = None,
    ) -> None:
        self._dirs: dict[SkillSource, Path] = {
            SkillSource.BUILTIN: config.BUILTIN_SKILLS_DIR,
            SkillSource.USER: config.USER_SKILLS_DIR,
        }
        if project_skills_dir is not None:
            self._dirs[SkillSource.PROJECT] = project_skills_dir
        self._restrict = set(restrict_to) if restrict_to is not None else None
        # name -> (source, dir)；每次访问重扫，skill 编辑器改完要立刻可见
        self._cache: dict[str, tuple[SkillSource, Path]] = {}
        self._loaded: dict[tuple[Path, float], Skill] = {}

    # ---------- 索引 ----------

    def _scan(self) -> dict[str, list[tuple[SkillSource, Path]]]:
        """name -> 各层命中，按 _LAYER_ORDER 升序。"""
        found: dict[str, list[tuple[SkillSource, Path]]] = {}
        for source in _LAYER_ORDER:
            base = self._dirs.get(source)
            if base is None:
                continue
            for d in loader.find_skill_dirs(base):
                try:
                    fm, _ = loader.read_head(d)
                except Exception as e:
                    logger.warning("跳过无效 skill %s: %s", d, e)
                    continue
                name = str(fm.get("name") or d.name)
                found.setdefault(name, []).append((source, d))
        return found

    def index(self) -> dict[str, tuple[SkillSource, Path]]:
        """name -> 生效的那一层。"""
        idx = {name: hits[-1] for name, hits in self._scan().items()}
        if self._restrict is not None:
            idx = {k: v for k, v in idx.items() if k in self._restrict}
        self._cache = idx
        return idx

    def names(self) -> list[str]:
        return sorted(self.index())

    # ---------- 产品侧 API ----------

    def list_all(self) -> list[SkillInfo]:
        """列表视图。只读 SKILL.md 头部，不加载 references（可能几十 KB）。"""
        out: list[SkillInfo] = []
        for name, hits in sorted(self._scan().items()):
            if self._restrict is not None and name not in self._restrict:
                continue
            source, d = hits[-1]
            try:
                fm, body = loader.read_head(d)
            except Exception:
                continue
            out.append(
                SkillInfo(
                    name=name,
                    description=str(fm.get("description") or ""),
                    source=source,
                    path=str(d),
                    meta=SkillMeta.parse(fm.get("metadata")),
                    instruction_chars=len(body),
                    references=_ls(d / "references"),
                    assets=_ls(d / "assets"),
                    scripts=_ls(d / "scripts"),
                    allowed_tools=fm.get("allowed-tools") or fm.get("allowed_tools"),
                    shadowed=[s for s, _ in hits[:-1]],
                )
            )
        return out

    def info(self, name: str) -> SkillInfo:
        for i in self.list_all():
            if i.name == name:
                return i
        raise KeyError(f"skill {name!r} 不存在")

    def dir_of(self, name: str) -> Path:
        idx = self._cache or self.index()
        if name not in idx:
            idx = self.index()
        try:
            return idx[name][1]
        except KeyError:
            raise KeyError(f"skill {name!r} 不存在（可用：{', '.join(sorted(idx))}）") from None

    def load(self, name: str) -> Skill:
        """完整加载（含 L3 资源）。按目录 mtime 缓存，编辑后自动失效。"""
        d = self.dir_of(name)
        key = (d, d.stat().st_mtime)
        hit = self._loaded.get(key)
        if hit is None:
            hit = load_skill_from_dir(d)
            self._loaded = {key: hit}  # 只留最近一个，避免长跑进程堆积
        return hit

    # ---------- ADK SkillRegistry 接口 ----------

    async def get_skill(self, *, name: str) -> Skill:
        return self.load(name)

    async def search_skills(self, *, query: str) -> list[Frontmatter]:
        """朴素关键词匹配。skill 规模是几十个量级，不需要向量检索。"""
        terms = [t for t in query.lower().split() if t]
        scored: list[tuple[int, Frontmatter]] = []
        for i in self.list_all():
            hay = f"{i.name} {i.description} {i.meta.domain or ''}".lower()
            score = sum(1 for t in terms if t in hay)
            if score or not terms:
                scored.append((score, Frontmatter(name=i.name, description=i.description)))
        scored.sort(key=lambda x: -x[0])
        return [fm for _, fm in scored]

    def search_tool_description(self) -> str | None:
        return (
            "按关键词搜索可用的写作规范 skill（学科、稿件环节、投稿会议名都可以做检索词）。"
            "拿到名字后用 load_skill 读取正文。"
        )


def _ls(d: Path) -> list[str]:
    if not d.is_dir():
        return []
    return sorted(p.relative_to(d).as_posix() for p in d.rglob("*") if p.is_file())
