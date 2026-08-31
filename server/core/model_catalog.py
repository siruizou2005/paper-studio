"""可选模型清单。

清单是**实测**出来的，不是照文档抄的：每个 id 都在本项目的 Vertex endpoint 上
真发过一次请求确认能通（`gemini-3-pro-preview` 就是这么被排除的，它 404）。
加新模型前先跑一次同样的验证，别让用户在下拉里选到一个调不通的。

hackathon_ok=False 的仍然列出来（本地/省钱场景可能想用），但界面上会标注：
比赛规则要求 Gemini 3.5 或更新。
"""

from __future__ import annotations

from typing import Any

CATALOG: list[dict[str, Any]] = [
    {"id": "gemini-3.7-flash", "label": "Gemini 3.7 Flash",
     "hint": "默认。快，改稿和编译自修够用", "hackathon_ok": True},
    {"id": "gemini-3.5-flash", "label": "Gemini 3.5 Flash",
     "hint": "上一代 Flash", "hackathon_ok": True},
    {"id": "gemini-3.1-pro-preview", "label": "Gemini 3.1 Pro",
     "hint": "更强也更慢，适合大段重写和论证梳理", "hackathon_ok": True},
    {"id": "gemini-2.5-pro", "label": "Gemini 2.5 Pro",
     "hint": "更老的 Pro", "hackathon_ok": False},
    {"id": "gemini-2.5-flash", "label": "Gemini 2.5 Flash",
     "hint": "更老的 Flash", "hackathon_ok": False},
    {"id": "gemini-2.5-flash-lite", "label": "Gemini 2.5 Flash-Lite",
     "hint": "最便宜，质量明显下降", "hackathon_ok": False},
]

EFFORTS = ["low", "medium", "high"]
