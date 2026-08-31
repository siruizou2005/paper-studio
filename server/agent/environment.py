"""沙箱环境：把 ADK 的文件/终端工具锁在论文项目目录里。

ADK 的 EnvironmentToolset 把模型给的路径原封不动交给 environment，
路径边界完全由 environment 负责 —— 所以沙箱写在这里最合适：

  写入   只允许项目 files/ 目录内（v1 靠 PreToolUse hook 事后拦截，
         这里从源头就出不去）
  读取   项目目录 + 只读引用目录（用户配的数据/代码/结果目录）
  终端   每一条命令都要用户在页面上点确认才执行（走 approvals）
"""

from __future__ import annotations

import asyncio
import logging
from pathlib import Path
from typing import Any, Callable, Iterable, Optional

from google.adk.environment import ExecutionResult
from google.adk.environment._local_environment import LocalEnvironment

from ..core import approvals

logger = logging.getLogger(__name__)


class SandboxViolation(PermissionError):
    pass


class ProjectEnvironment(LocalEnvironment):
    """工作目录 = 项目 files/；写入越界直接拒绝。"""

    def __init__(
        self,
        *,
        project_dir: Path,
        ref_dirs: Iterable[Path] = (),
        run_key: str = "",
        emit: Optional[Callable[[dict[str, Any]], None]] = None,
        allow_shell: bool = True,
        auto_shell: bool = False,
    ) -> None:
        super().__init__(working_dir=Path(project_dir).resolve())
        self._root = Path(project_dir).resolve()
        self._ref_dirs = [Path(d).resolve() for d in ref_dirs]
        self._run_key = run_key
        self._emit = emit
        self._allow_shell = allow_shell
        self._auto_shell = auto_shell

    # ---------- 路径守卫 ----------

    def _resolve(self, path: Path | str, *, write: bool) -> Path:
        p = Path(path)
        abs_p = (p if p.is_absolute() else self._root / p).resolve()

        if abs_p == self._root or self._root in abs_p.parents:
            return abs_p

        if not write:
            for d in self._ref_dirs:
                if abs_p == d or d in abs_p.parents:
                    return abs_p
            raise SandboxViolation(
                f"只能读取论文项目和已授权的引用目录，拒绝：{path}。"
                f"可读范围：{self._root}"
                + (f"，以及 {', '.join(map(str, self._ref_dirs))}" if self._ref_dirs else "")
            )

        raise SandboxViolation(
            f"引用目录是只读的，产出只能写进论文项目目录。被拦截的路径：{path}。"
            f"请把文件写到 {self._root} 里面。"
        )

    # ---------- 文件 ----------

    async def read_file(self, path: Path) -> bytes:
        return await asyncio.to_thread(self._resolve(path, write=False).read_bytes)

    async def write_file(self, path: Path, content: str | bytes) -> None:
        target = self._resolve(path, write=True)

        def _write() -> None:
            target.parent.mkdir(parents=True, exist_ok=True)
            if isinstance(content, bytes):
                target.write_bytes(content)
            else:
                target.write_text(content, encoding="utf-8")

        await asyncio.to_thread(_write)

    # ---------- 终端 ----------

    async def execute(self, command: str, *, timeout: float | None = None) -> ExecutionResult:
        """每条命令都挂起等用户在页面上确认。

        v1 的注释值得留着：能用 Read/Glob/Grep 解决的就别开终端 —— 这里的
        人工确认是有摩擦的，摩擦本身就是设计的一部分。
        """
        if not self._allow_shell:
            return ExecutionResult(exit_code=1, stderr="当前模式不允许执行终端命令。")

        # 「自动」档位：不再逐条询问。沙箱边界不变 —— 写入仍限于项目目录，
        # 引用目录仍然只读，systemd 的 CPU/内存配额仍然管着。
        if self._auto_shell:
            return await super().execute(command, timeout=timeout)

        verdict = await approvals.request_approval(
            run_key=self._run_key, tool="Bash", command=command,
            detail="", emit=self._emit,
        )
        if verdict["decision"] != "allow":
            why = verdict.get("reason") or "用户拒绝了这条命令"
            return ExecutionResult(
                exit_code=126,
                stderr=(f"{why}。别再重试同一条命令，换一种不需要终端的做法，"
                        f"或者先问用户要怎么办。"),
            )
        return await super().execute(command, timeout=timeout)
