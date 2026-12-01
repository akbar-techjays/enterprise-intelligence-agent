from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from agent.llm import llm_available
from app.api.routes import router
from app.core.config import get_settings
from app.core.db import index_ready

app = FastAPI(title="Enterprise Intelligence & Knowledge Reuse Agent", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in get_settings().cors_origins.split(",") if o.strip()],
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(router)


@app.get("/health")
def health():
    s = get_settings()
    return {"status": "ok", "llm_provider": s.llm_provider, "llm_model": s.llm_model, "llm_configured": llm_available(),
            "index_ready": index_ready()}
