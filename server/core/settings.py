"""全局默认设置 ~/.paper-studio/settings.json。

v1 没有这一层：每建一个项目都要重新设 skillSet、重新想对照版要不要。
这里存一份默认，新建项目时继承，项目内可再覆盖。
"""

from __future__ import annotations

from .. import config
from .models import GlobalSettings


def load() -> GlobalSettings:
    p = config.GLOBAL_SETTINGS_FILE
    if not p.exists():
        return GlobalSettings()
    try:
        return GlobalSettings.model_validate_json(p.read_text(encoding="utf-8"))
    except Exception:
        return GlobalSettings()  # 坏文件不该让应用起不来


def save(s: GlobalSettings) -> GlobalSettings:
    config.USER_HOME.mkdir(parents=True, exist_ok=True)
    config.GLOBAL_SETTINGS_FILE.write_text(
        s.model_dump_json(by_alias=True, indent=2), encoding="utf-8"
    )
    return s
