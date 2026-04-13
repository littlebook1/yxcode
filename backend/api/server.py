"""
FastAPI backend server for 弈星Code.

Routes:
  POST /chat    → SSE stream (text/event-stream)
  POST /reset   → Clear session history
  GET  /health  → Health check
  GET  /skills  → List available skills

Start:
  uvicorn backend.api.server:app --host 127.0.0.1 --port 8000
"""

import asyncio
import json
import os
import sys
from pathlib import Path
from typing import Optional

import yaml
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse

from backend.agent.core import AgentCore
from backend.agent.skills import SkillManager
from backend.providers.registry import get_role_providers, get_provider
from backend.tools.base import build_registry
from backend.api.models import (
    ChatRequest, ResetRequest, ResetMemoryRequest, AbortRequest, ConfirmRequest,
    HealthResponse, SkillsResponse, SessionsResponse,
)

# ── Global state (process-lifetime) ──────────────────────────────────────────

_config: dict = {}
_sessions: dict[str, AgentCore] = {}
_session_locks: dict[str, asyncio.Lock] = {}  # per-session concurrency lock
_skill_manager: Optional[SkillManager] = None
_role_providers: dict = {}


# ── Session persistence ───────────────────────────────────────────────────────

def _sessions_dir() -> Path:
    d = Path.home() / ".ccmin" / "sessions"
    d.mkdir(parents=True, exist_ok=True)
    return d

def _save_session(session_id: str, agent: AgentCore):
    try:
        path = _sessions_dir() / f"{session_id}.json"
        with path.open("w", encoding="utf-8") as f:
            json.dump(agent.context.to_dict(), f, ensure_ascii=False)
    except Exception:
        pass

def _load_all_sessions():
    """Restore persisted sessions into _sessions on startup."""
    global _sessions, _session_locks, _config, _skill_manager, _role_providers
    try:
        for path in _sessions_dir().glob("*.json"):
            session_id = path.stem
            try:
                with path.open("r", encoding="utf-8") as f:
                    data = json.load(f)
                agent = _make_agent(session_id)
                agent.context.load_from_dict(data)
                # Skip sessions with no meaningful user messages (e.g. skill-only ghost sessions)
                if agent.context.message_count == 0:
                    path.unlink(missing_ok=True)
                    continue
                _sessions[session_id] = agent
                if session_id not in _session_locks:
                    _session_locks[session_id] = asyncio.Lock()
            except Exception:
                pass
    except Exception:
        pass

def _make_agent(session_id: str) -> AgentCore:
    role_providers = _role_providers
    chat_provider = role_providers.get("chat") or get_provider(_config)
    active_model = _config["llm"]["active_model"]
    max_tokens = _config["llm"]["providers"][active_model]["max_tokens"]
    registry = build_registry()
    return AgentCore(
        provider=chat_provider,
        registry=registry,
        skills=_skill_manager,
        session_id=session_id,
        max_tokens=max_tokens,
        role_providers=role_providers,
    )


# ── Config loading ────────────────────────────────────────────────────────────

def _load_config() -> dict:
    """
    Load config.yaml from:
    1. ./config.yaml  (project-level)
    2. ~/.ccmin/config.yaml  (user-level)
    Raises RuntimeError if neither exists.
    """
    candidates = [
        Path("config.yaml"),
        Path.home() / ".ccmin" / "config.yaml",
    ]
    for path in candidates:
        if path.exists():
            with path.open("r", encoding="utf-8") as f:
                cfg = yaml.safe_load(f)
            return cfg
    raise RuntimeError(
        "No config.yaml found. Tried:\n"
        + "\n".join(f"  {p.resolve()}" for p in candidates)
    )


# ── Session management ────────────────────────────────────────────────────────

def _get_or_create_session(session_id: str) -> AgentCore:
    """Get existing session or create a new AgentCore for session_id."""
    global _sessions, _session_locks, _config, _skill_manager, _role_providers

    if session_id not in _session_locks:
        _session_locks[session_id] = asyncio.Lock()

    if session_id not in _sessions:
        role_providers = _role_providers
        chat_provider = role_providers.get("chat")
        if chat_provider is None:
            chat_provider = get_provider(_config)

        active_model = _config["llm"]["active_model"]
        max_tokens = _config["llm"]["providers"][active_model]["max_tokens"]

        registry = build_registry()

        _sessions[session_id] = AgentCore(
            provider=chat_provider,
            registry=registry,
            skills=_skill_manager,
            session_id=session_id,
            max_tokens=max_tokens,
            role_providers=role_providers,
        )

    return _sessions[session_id]


# ── App factory (for testability) ────────────────────────────────────────────

def create_app(config: Optional[dict] = None, role_providers: Optional[dict] = None) -> FastAPI:
    """
    Create and configure the FastAPI application.

    Args:
        config: Optional config dict (for testing). If None, loads from file.
        role_providers: Optional pre-built role providers dict (for testing).
    """
    global _config, _sessions, _skill_manager, _role_providers

    app = FastAPI(title="弈星Code", version="0.4.0")

    # Allow all origins (single-user local deployment)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Initialize global state immediately (not deferred to startup event,
    # because httpx ASGITransport does not trigger lifespan events)
    _sessions = {}

    if config is not None:
        _config = config
    else:
        _config = _load_config()

    if role_providers is not None:
        _role_providers = role_providers
    else:
        _role_providers = get_role_providers(_config)

    # Resolve skills directories: built-in + optional user-defined dirs from config
    server_dir = Path(__file__).parent.parent  # backend/
    skills_dirs = [str(server_dir / "skills")]

    # Support extra skills dirs from config: skills.extra_dirs (list of paths)
    extra_dirs = (_config.get("skills") or {}).get("extra_dirs", [])
    for d in extra_dirs:
        p = Path(d).expanduser()
        if p.exists():
            skills_dirs.append(str(p))

    _skill_manager = SkillManager(skills_dirs=skills_dirs)

    # Restore persisted sessions from disk
    _load_all_sessions()

    @app.get("/health", response_model=HealthResponse)
    async def health():
        return {"status": "ok"}

    @app.get("/skills", response_model=SkillsResponse)
    async def list_skills():
        if _skill_manager is None:
            return {"skills": []}
        names = [s["name"] for s in _skill_manager.list_skills()]
        return {"skills": names}

    @app.post("/chat")
    async def chat(request: ChatRequest):
        agent = _get_or_create_session(request.session_id)
        lock = _session_locks[request.session_id]

        async def event_stream():
            # Per-session lock: prevent concurrent requests from corrupting history
            async with lock:
                try:
                    async for event in agent.run_structured(
                        user_message=request.message,
                        current_file=request.current_file,
                        cwd=request.cwd,
                        attached_files=request.attached_files,
                        model_override=request.model_override,
                        mode=request.mode,
                    ):
                        yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"
                except Exception as e:
                    # Surface errors to client instead of silently dropping the stream
                    err = {"type": "error", "content": f"{type(e).__name__}: {e}"}
                    yield f"data: {json.dumps(err, ensure_ascii=False)}\n\n"
                    yield f"data: {json.dumps({'type': 'done'}, ensure_ascii=False)}\n\n"
                finally:
                    # Always persist session (covers normal end, abort, error, max-iterations)
                    _save_session(request.session_id, agent)

        return StreamingResponse(
            event_stream(),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "X-Accel-Buffering": "no",
            },
        )

    @app.post("/reset")
    async def reset(request: ResetRequest):
        if request.session_id in _sessions:
            _sessions[request.session_id].reset()
        return {"status": "ok"}

    @app.post("/reset_memory")
    async def reset_memory(request: ResetMemoryRequest):
        if request.session_id in _sessions:
            _sessions[request.session_id].context.reset_memory()
        return {"ok": True}

    @app.post("/abort")
    async def abort(request: AbortRequest):
        if request.session_id in _sessions:
            _sessions[request.session_id].abort()
        return {"ok": True}

    @app.post("/confirm")
    async def confirm(request: ConfirmRequest):
        if request.session_id in _sessions:
            _sessions[request.session_id].set_confirm_result(request.confirm_id, request.approved)
        return {"ok": True}

    @app.get("/sessions", response_model=SessionsResponse)
    async def list_sessions():
        sessions = []
        for sid, agent in _sessions.items():
            ctx = agent.context
            sessions.append({
                "id": sid,
                "created_at": ctx.created_at,
                "message_count": ctx.message_count,
                "preview": ctx.preview,
            })
        return {"sessions": sessions}

    @app.delete("/sessions/{session_id}")
    async def delete_session(session_id: str):
        _sessions.pop(session_id, None)
        _session_locks.pop(session_id, None)
        try:
            (_sessions_dir() / f"{session_id}.json").unlink(missing_ok=True)
        except Exception:
            pass
        return {"ok": True}

    @app.get("/sessions/{session_id}/messages")
    async def get_session_messages(session_id: str):
        agent = _get_or_create_session(session_id)
        # Return only user/assistant messages (skip system/tool internals)
        msgs = []
        for m in agent.context.messages:
            role = m.get("role")
            if role == "user":
                msgs.append({"role": "user", "content": m.get("content", "")})
            elif role == "assistant" and m.get("content"):
                msgs.append({"role": "assistant", "content": m.get("content", "")})
        return {"messages": msgs}

    return app


# ── Default app instance (for uvicorn) ───────────────────────────────────────

app = create_app()
