"""全局路径与环境配置。任何模块 import 它都能拿到一致的目录布局。

目录约定
--------
REPO_ROOT/
  skills/                 内置 skill（跟产品走，进版本库）
  presets/                内置预设
  data/projects/<id>/     项目工作区（运行时数据，不进版本库）
USER_HOME/.paper-studio/
  skills/                 用户 skill（跟人走）
  presets/                用户预设
  settings.json           全局默认配置
"""

from __future__ import annotations

import os
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent

# 项目根的 .env 必须在读取任何环境变量之前加载
try:
    from dotenv import load_dotenv
    load_dotenv(REPO_ROOT / ".env")
except ImportError:
    pass

# ---------- 内置资源（随产品分发） ----------
BUILTIN_SKILLS_DIR = REPO_ROOT / "skills"
BUILTIN_PRESETS_DIR = REPO_ROOT / "presets"
LANG_PROFILES_DIR = Path(__file__).resolve().parent / "langs" / "profiles"

# ---------- 用户级资源 ----------
# 部署到 VM 时用 PAPER_STUDIO_HOME 指到 /var/lib/paper-studio
USER_HOME = Path(os.environ.get("PAPER_STUDIO_HOME") or (Path.home() / ".paper-studio"))
USER_SKILLS_DIR = USER_HOME / "skills"
USER_PRESETS_DIR = USER_HOME / "presets"
USER_LANGS_DIR = USER_HOME / "languages"   # 用户自定义语言档案，同名覆盖内置
GLOBAL_SETTINGS_FILE = USER_HOME / "settings.json"

# ---------- 运行时数据 ----------
DATA_DIR = Path(os.environ.get("PAPER_STUDIO_DATA") or (REPO_ROOT / "data"))
PROJECTS_DIR = DATA_DIR / "projects"

# 项目内的 skill 目录名（跟论文走，导出 ZIP 一起带上）
PROJECT_SKILLS_DIRNAME = ".skills"

# ---------- 模型 ----------
# 比赛规则要求 "Gemini 3.5 or newer"。Flash 线已到 3.7，Pro 线最新是
# gemini-3.1-pro-preview —— 版本号错位，用 Pro 会在型号串上写着 3.1，
# 所以默认锁 Flash。
DEFAULT_MODEL = os.environ.get("PAPER_MODEL") or "gemini-3.7-flash"

# ---------- 访问控制 ----------
# 部署到公网时设一个共享 token 给评委/协作者；留空表示不校验（本地开发）
ACCESS_TOKEN = os.environ.get("PAPER_STUDIO_TOKEN") or ""


def ensure_dirs() -> None:
    """创建所有运行时需要写入的目录。只在启动和 CLI 入口调用一次。"""
    for d in (PROJECTS_DIR, USER_SKILLS_DIR, USER_PRESETS_DIR, USER_LANGS_DIR):
        d.mkdir(parents=True, exist_ok=True)
