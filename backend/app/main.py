import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from .config import get_settings
from .database import SessionLocal, init_db
from .routers import admin, agent, analytics, auth, documents, goals, intel, memory, notifications, plans, search, tasks
from .services import embeddings, llm, notifier, realtime

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("app")
settings = get_settings()

realtime.install(SessionLocal)  # publish every committed change to the live stream


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    info = embeddings.embedder_info()  # loads the embedding model once at startup
    log.info("Embeddings: %s | LLM configured: %s (%s)", info["signature"], llm.is_configured(), settings.llm_model)
    realtime.bus.bind(asyncio.get_running_loop())
    monitor = asyncio.create_task(notifier.monitor_loop()) if settings.monitor_enabled else None
    if monitor:
        log.info("AI monitor running every %ss", settings.monitor_interval_seconds)
    yield
    if monitor:
        monitor.cancel()


app = FastAPI(
    lifespan=lifespan,
    title="Unified AI Platform API",
    description="Intelligent Task Management, Knowledge Retrieval (RAG) and Workflow Automation",
    version="3.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(RequestValidationError)
async def validation_handler(_: Request, exc: RequestValidationError):
    """Turn pydantic errors into one readable message for the UI."""
    messages = []
    for err in exc.errors():
        field = ".".join(str(p) for p in err.get("loc", []) if p not in ("body", "query", "path"))
        msg = err.get("msg", "Invalid value").replace("Value error, ", "")
        messages.append(f"{field}: {msg}" if field else msg)
    return JSONResponse(status_code=422, content={"detail": "; ".join(messages) or "Invalid input"})


@app.exception_handler(Exception)
async def unhandled_handler(_: Request, exc: Exception):
    log.exception("Unhandled error")
    return JSONResponse(status_code=500, content={"detail": "Internal server error. Check the backend console for details."})


app.include_router(auth.router)
app.include_router(tasks.router)
app.include_router(documents.router)
app.include_router(agent.router)
app.include_router(analytics.router)
app.include_router(goals.router)
app.include_router(search.router)
app.include_router(admin.router)
# v3: intelligence layer
app.include_router(intel.router)
app.include_router(plans.router)
app.include_router(memory.router)
app.include_router(notifications.router)


@app.get("/api/health", tags=["System"])
def health():
    info = embeddings.embedder_info()
    return {
        "status": "ok",
        "llm": {"configured": llm.is_configured(), "model": settings.llm_model, "base_url": settings.llm_base_url},
        "embeddings": {"provider": info["provider"], "signature": info["signature"], "fallback_reason": info["fallback_reason"]},
        "realtime": "sse",
        "monitor": {"enabled": settings.monitor_enabled, "interval_seconds": settings.monitor_interval_seconds},
        "version": "3.0.0",
    }
