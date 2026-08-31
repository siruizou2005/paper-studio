"""项目配置与全局设置。

对外（project.json、HTTP API）一律 camelCase，与 v1 保持一致 —— 这样 M1 直译完
可以直接把 v1 的前端指过来跑，白拿一次集成测试。代码内部用 snake_case。
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

from .. import config
from ..skills.models import SkillMode, SkillSelection


def _camel(s: str) -> str:
    head, *rest = s.split("_")
    return head + "".join(w.capitalize() for w in rest)


class Wire(BaseModel):
    """对外 camelCase、对内 snake_case 的基类。"""

    model_config = ConfigDict(
        alias_generator=_camel,
        populate_by_name=True,
        protected_namespaces=(),
    )


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


# ---------- 语言 ----------

CHAT_LANG_AUTO = "auto"


class LanguageConfig(Wire):
    """v1 把「中文」一个词粘死了四件事，这里拆开。"""

    paper: str = Field(default="en", description="论文正文语言，决定主文件的写作规范")
    companions: list[str] = Field(
        default_factory=list,
        description="对照版语言 code 列表，可多个；main.<code>.tex 并存",
    )
    chat: str = Field(
        default=CHAT_LANG_AUTO,
        description="助手回复语言；auto = 跟随用户输入",
    )

    def all_variants(self) -> list[str]:
        """编译时要产出的全部变体：'main' + 各对照版 code。"""
        return ["main", *self.companions]


# ---------- 模型 ----------


class ModelConfig(Wire):
    id: str = Field(default_factory=lambda: config.DEFAULT_MODEL)
    effort: Optional[Literal["low", "medium", "high"]] = None


# ---------- Skill ----------

Mode = Literal["write", "ask", "translate"]


class SkillConfig(Wire):
    """项目级 skill 选择，可按模式覆盖。"""

    resident: list[str] = Field(default_factory=list)
    on_demand: list[str] = Field(default_factory=list)
    by_mode: dict[str, SkillSelection] = Field(
        default_factory=dict,
        description="write/ask/translate 各自覆盖；缺省沿用顶层",
    )

    def selection_for(self, mode: Mode) -> SkillSelection:
        override = self.by_mode.get(mode)
        if override is not None:
            return override
        return SkillSelection(resident=list(self.resident), on_demand=list(self.on_demand))

    def mode_of(self, name: str) -> SkillMode:
        return SkillSelection(resident=self.resident, on_demand=self.on_demand).mode_of(name)


# ---------- 项目 ----------


class ProjectMeta(Wire):
    id: str
    name: str
    main_tex: str = "main.tex"

    created_at: str = Field(default_factory=now_iso)
    updated_at: str = Field(default_factory=now_iso)

    # 版本系统内部状态（直译自 v1 versions.js）
    version_seq: int = 0
    last_digest: Optional[str] = None

    languages: LanguageConfig = Field(default_factory=LanguageConfig)
    skills: SkillConfig = Field(default_factory=SkillConfig)
    model: ModelConfig = Field(default_factory=ModelConfig)

    ref_dirs: list[str] = Field(
        default_factory=list,
        description="只读引用目录：agent 可读可搜，写入被硬性拦截",
    )
    shell_policy: Literal["ask", "auto", "off"] = Field(
        default="ask",
        description=(
            "终端命令的放行档位。ask=每条人工确认（默认，摩擦是设计的一部分）；"
            "auto=沙箱内自动执行不再询问；off=完全不给终端。"
            "注意 auto 只是免去询问，沙箱边界不变：写入仍限于项目目录，"
            "引用目录仍然只读。"
        ),
    )
    preset_from: Optional[str] = Field(default=None, description="由哪个预设创建，仅作记录")

    ui: dict[str, Any] = Field(default_factory=dict, description="前端自由存放的视图状态")

    def touch(self) -> None:
        self.updated_at = now_iso()


# ---------- 全局默认 ----------


class GlobalSettings(Wire):
    """~/.paper-studio/settings.json。新建项目时的默认值来源。

    v1 没有这一层，每建一个项目都要重设一遍 skillSet —— 纯粹是折磨。
    """

    languages: LanguageConfig = Field(default_factory=LanguageConfig)
    skills: SkillConfig = Field(default_factory=SkillConfig)
    model: ModelConfig = Field(default_factory=ModelConfig)
    ui_language: str = Field(default="zh-Hans", description="界面语言")
    default_preset: Optional[str] = None


# ---------- 预设 ----------


class Preset(Wire):
    """一组（语言 + skill + 模型）的命名组合，新建项目时一次配好。"""

    name: str
    label: str
    description: str = ""
    languages: LanguageConfig = Field(default_factory=LanguageConfig)
    skills: SkillConfig = Field(default_factory=SkillConfig)
    model: Optional[ModelConfig] = None

    def apply_to(self, meta: ProjectMeta) -> ProjectMeta:
        meta.languages = self.languages.model_copy(deep=True)
        meta.skills = self.skills.model_copy(deep=True)
        if self.model is not None:
            meta.model = self.model.model_copy(deep=True)
        meta.preset_from = self.name
        return meta
