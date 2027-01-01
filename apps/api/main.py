"""FastAPI Application Factory cho Phim Trường AI Việt (/api/v1 & WebSocket)."""

from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from apps.api.config import REPO_ROOT, Settings, load_settings
from apps.api.db.session import create_db_engine, create_session_factory, init_db_schema
from apps.api.modules.dag_engine.executor import DAGDataflowExecutor
from apps.api.modules.dag_engine.live_gpu_backend import LiveStudioGPUBackend
from apps.api.modules.dag_engine.runners import DAGNodeRunners, GPUMediaBackend
from apps.api.modules.llm_director.adapter import LLMProviderAdapter
from apps.api.modules.vast_ssh.orchestrator import VastGPUOrchestrator
from apps.api.routers import (
    costs,
    editor,
    episodes_dag,
    gpu_vast,
    jobs,
    script_studio,
    themes_packs,
)
from apps.api.ws_manager import EpisodeWebSocketHub


def create_app(
    settings: Settings | None = None,
    *,
    auto_create_schema: bool = False,
    llm_adapter: LLMProviderAdapter | None = None,
    gpu_backend: GPUMediaBackend | None = None,
    gpu_orchestrator: VastGPUOrchestrator | None = None,
    work_dir: Path | None = None,
) -> FastAPI:
    cfg = settings or load_settings()
    runtime_dir = (work_dir or (REPO_ROOT / ".scratch" / "dag_runtime")).resolve()
    engine = create_db_engine(cfg.database_url)
    session_factory = create_session_factory(engine)
    ws_hub = EpisodeWebSocketHub()

    resolved_gpu_backend: GPUMediaBackend = gpu_backend or LiveStudioGPUBackend(
        cfg, work_dir=runtime_dir
    )
    runners = DAGNodeRunners(
        cfg,
        llm_adapter=llm_adapter,
        gpu_backend=resolved_gpu_backend,
        work_dir=runtime_dir,
    )
    dag_executor = DAGDataflowExecutor(runners, event_callback=ws_hub.broadcast)
    orchestrator = gpu_orchestrator or VastGPUOrchestrator(cfg)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):  # type: ignore[no-untyped-def]
        if auto_create_schema:
            await init_db_schema(engine)
        yield
        await engine.dispose()

    app = FastAPI(
        title="Phim Trường AI Việt — Studio Orchestrator API",
        version="0.2.0",
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(
        _request: Request, exc: Exception
    ) -> JSONResponse:
        safe_msg = cfg.redact_secrets(str(exc))
        return JSONResponse(
            status_code=500,
            content={"detail": f"Lỗi máy chủ nội bộ: {safe_msg}"},
        )

    app.state.settings = cfg
    app.state.llm_adapter = llm_adapter
    app.state.engine = engine
    app.state.session_factory = session_factory
    app.state.ws_hub = ws_hub
    app.state.dag_executor = dag_executor
    app.state.gpu_orchestrator = orchestrator
    app.state.work_dir = runtime_dir

    @app.get("/api/v1/health")
    async def health_check() -> dict[str, Any]:
        return {
            "status": "ok",
            "service": "vnfilm-studio-api",
            "version": "0.2.0",
            "llm_provider": cfg.llm_provider,
        }

    app.include_router(themes_packs.router, prefix="/api/v1")
    app.include_router(episodes_dag.router, prefix="/api/v1")
    app.include_router(gpu_vast.router, prefix="/api/v1")
    app.include_router(costs.router, prefix="/api/v1")
    app.include_router(jobs.router, prefix="/api/v1")
    app.include_router(editor.router, prefix="/api/v1")
    app.include_router(script_studio.router, prefix="/api/v1")

    @app.websocket("/ws/episodes/{episode_id}")
    async def episode_websocket_endpoint(
        websocket: WebSocket,
        episode_id: str,
        last_seq: int = 0,
    ) -> None:
        await ws_hub.connect(episode_id, websocket)
        await websocket.send_json(
            {
                "event": "connected",
                "episode_id": episode_id,
                "latest_seq": ws_hub.latest_seq(episode_id),
            }
        )
        if last_seq > 0:
            for missed in ws_hub.get_events_since(episode_id, last_seq):
                await websocket.send_json({**missed, "replayed": True})
        try:
            while True:
                msg = await websocket.receive_text()
                if msg.strip().lower() == "ping":
                    await websocket.send_json({"event": "pong", "episode_id": episode_id})
        except WebSocketDisconnect:
            ws_hub.disconnect(episode_id, websocket)

    return app


app = create_app()
