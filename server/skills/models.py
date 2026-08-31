"""Skill 的产品侧模型。

ADK 的 google.adk.skills.Skill 只描述"一个 skill 是什么"，不关心它从哪来、
在某个项目里是开是关。这里补上这两件事：

  来源层 (SkillSource)  builtin / user / project —— 决定能不能改、导出时带不带
  生效档位 (SkillMode)  off / on_demand / resident

「常驻」这一档是 ADK 没有的。SkillToolset 只提供"按需"：skill 的 description
进 list_skills，模型自己决定要不要 load。但像 econ-write 这种每次写作都该遵守的
规范，不能赌模型想起来去 load —— 常驻档会把 SKILL.md 正文直接拼进系统提示。

frontmatter 的自定义字段一律放在 metadata 下（ADK 顶层只认 name/description/
license/allowed-tools/metadata/compatibility 六个 key，多写会被拒）。
本产品约定的 metadata key 见 SkillMeta。
"""

from __future__ import annotations

from enum import Enum
from typing import Any, Optional

from pydantic import BaseModel, Field


class SkillSource(str, Enum):
    """skill 从哪一层来。优先级 project > user > builtin，同名覆盖。"""

    BUILTIN = "builtin"   # <repo>/skills/            跟产品走
    USER = "user"         # ~/.paper-studio/skills/   跟人走
    PROJECT = "project"   # <项目>/.skills/           跟论文走，导出 ZIP 一起带

    @property
    def editable(self) -> bool:
        """内置 skill 只读；想改就复制一份到用户层或项目层。"""
        return self is not SkillSource.BUILTIN


class SkillMode(str, Enum):
    OFF = "off"                # 完全不加载
    ON_DEMAND = "on_demand"    # 进 list_skills，模型自己决定 load（ADK 默认行为）
    RESIDENT = "resident"      # SKILL.md 正文直接注入系统提示，每轮必然生效


class SkillMeta(BaseModel):
    """本产品在 frontmatter.metadata 下约定的字段。

    v1 把这些硬编码在 agent.js:47-75 的 SKILL_SETS 里，导致加一个学科要改源码。
    搬到这里之后，加一个学科 = 加一个文件夹。
    """

    domain: Optional[str] = Field(default=None, description="学科，如 economics / cs")
    persona: Optional[str] = Field(
        default=None, description="助手自称，如「经济学论文助手」"
    )
    translator: Optional[str] = Field(
        default=None, description="翻译时的角色，如「严谨的经济学学术译者」"
    )
    terms: Optional[str] = Field(
        default=None, description="术语约定，覆盖语言档案的 term_policy"
    )
    guide: Optional[str] = Field(
        default=None, description="一句话概括本 skill 的写作规范，进系统提示"
    )
    default_mode: SkillMode = Field(
        default=SkillMode.ON_DEMAND, description="建议档位，新项目启用时的默认值"
    )
    languages: list[str] = Field(
        default_factory=list, description="适用语言 code；空 = 通用"
    )

    @classmethod
    def parse(cls, metadata: dict[str, Any] | None) -> "SkillMeta":
        """从 frontmatter.metadata 里挑出我们认识的字段，其余忽略。

        ADK 自己占用 adk_ 前缀（adk_additional_tools / adk_inject_state），
        不要碰。
        """
        if not metadata:
            return cls()
        known = {k: v for k, v in metadata.items() if k in cls.model_fields}
        try:
            return cls.model_validate(known)
        except Exception:
            return cls()


class SkillInfo(BaseModel):
    """列表展示用的轻量信息，不含 SKILL.md 正文（正文可能几万字）。"""

    name: str
    description: str
    source: SkillSource
    path: str
    meta: SkillMeta = Field(default_factory=SkillMeta)

    instruction_chars: int = Field(default=0, description="SKILL.md 正文字符数")
    references: list[str] = Field(default_factory=list)
    assets: list[str] = Field(default_factory=list)
    scripts: list[str] = Field(default_factory=list)
    allowed_tools: Optional[str] = None

    shadowed: list[SkillSource] = Field(
        default_factory=list,
        description="被本 skill 遮蔽的同名下层来源，界面上提示用户「你改的是哪一份」",
    )

    @property
    def editable(self) -> bool:
        return self.source.editable

    @property
    def approx_tokens(self) -> int:
        """粗估 token 数。中英混排按 ~3 字符/token 算，够用来提醒常驻的代价。"""
        return self.instruction_chars // 3


class SkillSelection(BaseModel):
    """一个项目对 skill 的选择。存进 project.json 的 skills 字段。"""

    resident: list[str] = Field(default_factory=list)
    on_demand: list[str] = Field(default_factory=list)

    def mode_of(self, name: str) -> SkillMode:
        if name in self.resident:
            return SkillMode.RESIDENT
        if name in self.on_demand:
            return SkillMode.ON_DEMAND
        return SkillMode.OFF

    def set_mode(self, name: str, mode: SkillMode) -> None:
        self.resident = [n for n in self.resident if n != name]
        self.on_demand = [n for n in self.on_demand if n != name]
        if mode is SkillMode.RESIDENT:
            self.resident.append(name)
        elif mode is SkillMode.ON_DEMAND:
            self.on_demand.append(name)

    @property
    def active(self) -> list[str]:
        return [*self.resident, *self.on_demand]
