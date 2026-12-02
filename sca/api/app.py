"""FastAPI application factory for sca-agent.

``create_app`` builds the app with the approvals router. The LangGraph
checkpointer is created in the app **lifespan** (via
:func:`sca.config.get_checkpointer`) unless one is passed in explicitly — the
async savers bind to the running event loop, so they must be constructed inside
the server's loop. The compiled graph (``app.state.graph``) is compiled with
that checkpointer so HITL interrupts persist and can be resumed over HTTP.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import TYPE_CHECKING, Any

from fastapi import FastAPI

import sca
from sca.api.routers.approvals import router as approvals_router
from sca.config import Settings, get_checkpointer, get_settings
from sca.graphs.top_level import build_top_level_graph

if TYPE_CHECKING:
    from langgraph.checkpoint.base import BaseCheckpointSaver

__all__ = ["create_app", "app"]


def create_app(
    settings: Settings | None = None,
    checkpointer: BaseCheckpointSaver[Any] | None = None,
) -> FastAPI:
    """Create the FastAPI app.

    - ``settings``: defaults to the process-wide :func:`get_settings`.
    - ``checkpointer``: an already-constructed saver (must belong to the
      server's event loop). When omitted, one is built from
      ``settings.sca_checkpointer`` during the app lifespan.
    """
    settings = settings if settings is not None else get_settings()

    @asynccontextmanager
    async def lifespan(fastapi_app: FastAPI) -> AsyncIterator[None]:
        cp = checkpointer
        if cp is None:
            cp = await get_checkpointer(settings)
        fastapi_app.state.checkpointer = cp
        fastapi_app.state.graph = build_top_level_graph(checkpointer=cp)
        yield

    fastapi_app = FastAPI(title="sca-agent", version=sca.__version__, lifespan=lifespan)
    fastapi_app.state.settings = settings
    if checkpointer is not None:
        # eager wiring when the caller owns the saver (e.g. tests)
        fastapi_app.state.checkpointer = checkpointer
        fastapi_app.state.graph = build_top_level_graph(checkpointer=checkpointer)
    fastapi_app.include_router(approvals_router)

    @fastapi_app.get("/health")
    async def health() -> dict[str, Any]:
        """Liveness/readiness probe (container HEALTHCHECK and k8s probes hit this)."""
        graph = getattr(fastapi_app.state, "graph", None)
        return {
            "status": "ok",
            "checkpointer": settings.sca_checkpointer,
            "graph_compiled": graph is not None,
        }

    return fastapi_app


app = create_app()
"""Module-level ASGI app (uvicorn ``sca.api.app:app``); checkpointer is built in lifespan."""
