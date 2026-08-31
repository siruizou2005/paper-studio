"""FastAPI 入口。

对外的 API 形状与 v1 保持一致，这样 M1 完成后可以把 v1 的前端直接指过来跑，
白拿一次集成测试；v2 新增的能力（语言 / skill / 预设 / 设置）走新增端点。
"""

from __future__ import annotations

import logging
import os
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import config
from .api import (chat, compile_api, files, languages_api, projects, settings_api,
                  skills_api, versions_api)
from .core.store import HttpError

logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"),
                    format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("paper-studio")

app = FastAPI(title="Paper Studio", version="2.0.0", docs_url="/api/docs")

# 本地开发时前端在 5181，后端在 8788
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://localhost:5180", "http://localhost:5181"],
    allow_credentials=True, allow_methods=["*"], allow_headers=["*"],
)


@app.middleware("http")
async def access_token_guard(request: Request, call_next):
    """部署到公网时用共享 token 挡一下。留空 = 不校验（本地开发）。"""
    # /api/health 放开：给监控和部署自检用，不含任何敏感信息
    guarded = request.url.path.startswith("/api") and request.url.path != "/api/health"
    if config.ACCESS_TOKEN and guarded:
        supplied = (request.headers.get("x-access-token")
                    or request.query_params.get("token") or "")
        if supplied != config.ACCESS_TOKEN:
            return JSONResponse({"detail": "invalid access token"}, status_code=401)
    return await call_next(request)


@app.exception_handler(HttpError)
async def _http_error(_request: Request, exc: HttpError):
    return JSONResponse({"detail": exc.message}, status_code=exc.status)


for r in (projects.router, files.router, compile_api.router, versions_api.router,
          chat.router, skills_api.router, languages_api.router, settings_api.router):
    app.include_router(r, prefix="/api")


@app.get("/api/health")
async def health():
    return {"ok": True, "version": "2.0.0", "model": config.DEFAULT_MODEL}


@app.on_event("startup")
async def _startup():
    config.ensure_dirs()
    log.info("data=%s  builtin skills=%s  user home=%s",
             config.PROJECTS_DIR, config.BUILTIN_SKILLS_DIR, config.USER_HOME)


# 生产模式：把打包好的前端挂在根路径
_dist = Path(__file__).resolve().parent.parent / "web" / "dist"
if _dist.is_dir():
    app.mount("/assets", StaticFiles(directory=_dist / "assets"), name="assets")

    @app.get("/{full_path:path}")
    async def spa(full_path: str):
        if full_path.startswith("api/"):
            raise HTTPException(404, "not found")
        # 真实存在的静态文件优先（pdf.js 的 cmaps / standard_fonts 等），
        # 其余一律回 index.html 交给前端路由
        candidate = (_dist / full_path).resolve()
        if full_path and _dist.resolve() in candidate.parents and candidate.is_file():
            return FileResponse(candidate)
        return FileResponse(_dist / "index.html")
