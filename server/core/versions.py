"""版本存储：内容寻址（CAS）+ 每版本一份 manifest。

直译自 v1 server/versions.js，布局与旧数据完全兼容：

    versions/
      objects/ab/cdef...      blob（sha256 命名，两级分桶）
      v001/meta.json
      v001/manifest.json      { "paper.tex": {"h": ..., "size": ...}, ... }

未改动的文件（图片、sty 等）在所有版本间只存一份，不随版本数膨胀。
还保留了对 v1 早期"全量拷 files/"旧格式的兼容读取。

核心层一律同步实现；FastAPI 的同步路由本来就跑在线程池里，agent 侧用
asyncio.to_thread 调。串行化用 threading.Lock，语义等价于 v1 的 promise 链。
"""

from __future__ import annotations

import hashlib
import shutil
import threading
from pathlib import Path
from typing import Any, Optional

from .models import ProjectMeta, now_iso
from .store import (HttpError, files_dir, read_meta, safe_join, tree_digest,
                    versions_dir, write_meta)

# 不进快照的目录，与 v1 SKIP 一致
SKIP = frozenset({"build", "node_modules", ".git", "__MACOSX", ".DS_Store"})

_snapshot_locks: dict[str, threading.Lock] = {}
_locks_guard = threading.Lock()


def _lock_for(pid: str) -> threading.Lock:
    with _locks_guard:
        return _snapshot_locks.setdefault(pid, threading.Lock())


# ---------- CAS ----------


def objects_dir(pid: str) -> Path:
    return versions_dir(pid) / "objects"


def blob_path(pid: str, h: str) -> Path:
    return objects_dir(pid) / h[:2] / h[2:]


def store_blob(pid: str, data: bytes) -> str:
    h = hashlib.sha256(data).hexdigest()
    dest = blob_path(pid, h)
    if not dest.exists():
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
    return h


def read_blob(pid: str, h: str) -> bytes:
    return blob_path(pid, h).read_bytes()


# ---------- manifest ----------


def build_manifest(pid: str) -> dict[str, dict[str, Any]]:
    manifest: dict[str, dict[str, Any]] = {}

    def walk(d: Path, rel: str) -> None:
        if not d.is_dir():
            return
        for e in sorted(d.iterdir(), key=lambda x: x.name):
            if e.name in SKIP:
                continue
            r = f"{rel}/{e.name}" if rel else e.name
            if e.is_dir():
                walk(e, r)
            else:
                data = e.read_bytes()
                manifest[r] = {"h": store_blob(pid, data), "size": len(data)}

    walk(files_dir(pid), "")
    return manifest


def read_manifest(pid: str, vid: str) -> dict[str, dict[str, Any]]:
    import json

    d = safe_join(versions_dir(pid), vid)
    mf = d / "manifest.json"
    if mf.exists():
        return json.loads(mf.read_text(encoding="utf-8"))

    # 旧格式：版本目录里是 files/ 的全量拷贝，读的时候顺手转成 CAS
    legacy = d / "files"
    if not legacy.exists():
        raise HttpError(404, f"version {vid} not found")
    manifest: dict[str, dict[str, Any]] = {}

    def walk(dd: Path, rel: str) -> None:
        for e in sorted(dd.iterdir(), key=lambda x: x.name):
            if e.name == ".DS_Store":
                continue
            r = f"{rel}/{e.name}" if rel else e.name
            if e.is_dir():
                walk(e, r)
            else:
                data = e.read_bytes()
                manifest[r] = {"h": store_blob(pid, data), "size": len(data)}

    walk(legacy, "")
    return manifest


# ---------- 快照 / 恢复 ----------


def snapshot(pid: str, *, message: str = "", source: str = "manual",
             chat_id: Optional[str] = None) -> dict[str, Any]:
    import json

    meta: ProjectMeta = read_meta(pid)
    meta.version_seq = (meta.version_seq or 0) + 1
    vid = f"v{meta.version_seq:03d}"
    d = versions_dir(pid) / vid
    d.mkdir(parents=True, exist_ok=True)

    manifest = build_manifest(pid)
    (d / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")

    info = {
        "id": vid,
        "seq": meta.version_seq,
        "message": (message or "")[:200] or "(无说明)",
        "source": source,
        "chatId": chat_id,
        "fileCount": len(manifest),
        "createdAt": now_iso(),
    }
    (d / "meta.json").write_text(json.dumps(info, ensure_ascii=False, indent=2), encoding="utf-8")

    meta.last_digest = tree_digest(pid)
    write_meta(meta)
    return info


def snapshot_if_changed(pid: str, *, message: str = "",
                        source: str = "manual") -> Optional[dict[str, Any]]:
    """工作区相对最近一次存档有变化时才存档（人工编辑 → 编译时走这里）。"""
    with _lock_for(pid):
        digest = tree_digest(pid)
        meta = read_meta(pid)
        if meta.last_digest == digest:
            return None
        return snapshot(pid, message=message, source=source)


def list_versions(pid: str) -> list[dict[str, Any]]:
    import json

    d = versions_dir(pid)
    out: list[dict[str, Any]] = []
    if not d.is_dir():
        return out
    for entry in d.iterdir():
        if entry.name == "objects" or not entry.is_dir():
            continue
        try:
            out.append(json.loads((entry / "meta.json").read_text(encoding="utf-8")))
        except Exception:
            continue
    out.sort(key=lambda m: m.get("seq", 0), reverse=True)
    return out


def read_version_meta(pid: str, vid: str) -> dict[str, Any]:
    import json

    try:
        return json.loads((safe_join(versions_dir(pid), vid) / "meta.json").read_text("utf-8"))
    except FileNotFoundError:
        raise HttpError(404, f"version {vid} not found") from None


def restore_version(pid: str, vid: str) -> dict[str, Any]:
    """恢复前先自动备份当前状态，恢复后再存一版 —— 两步都可回溯。"""
    manifest = read_manifest(pid, vid)
    backup = snapshot(pid, message=f"恢复 {vid} 前的自动备份", source="auto")

    base = files_dir(pid)
    shutil.rmtree(base, ignore_errors=True)
    for rel, entry in manifest.items():
        dest = safe_join(base, rel)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(read_blob(pid, entry["h"]))

    restored = snapshot(pid, message=f"恢复自 {vid}", source="restore")
    return {"backup": backup, "restored": restored}


def read_version_file(pid: str, vid: str, rel: str) -> str:
    manifest = read_manifest(pid, vid)
    entry = manifest.get(rel)
    if entry is None:
        raise HttpError(404, "file not in this version")
    return read_blob(pid, entry["h"]).decode("utf-8", errors="replace")
