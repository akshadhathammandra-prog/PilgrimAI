import os
import sys
from pathlib import Path
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse

# Ensure root backend directory is in sys.path
backend_dir = Path(__file__).resolve().parent.parent
if str(backend_dir) not in sys.path:
    sys.path.insert(0, str(backend_dir))

from app.api.chat import router as chat_router, get_rag_service

app = FastAPI(
    title="PilgrimAI Local Offline RAG API",
    description="100% Local Offline RAG pipeline using Qdrant (on-disk), BM25, RRF, Cross-Encoder, and Ollama Qwen2.5.",
    version="3.0.0"
)

@app.on_event("startup")
async def startup_event():
    """Pre-warm the RAG service on server boot to avoid cold-start latency."""
    try:
        get_rag_service()
    except Exception as e:
        print(f"Warning: RAG service pre-warm failed: {e}")

# Enable CORS for local testing / frontends
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Include Chat Router
app.include_router(chat_router)

# Mount Static Web Assets
static_dir = Path(__file__).resolve().parent / "static"
if static_dir.exists():
    app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")

@app.get("/", tags=["UI"])
async def root():
    """Serve web chat UI interface at root URL."""
    index_file = static_dir / "index.html"
    if index_file.exists():
        return FileResponse(index_file)
    return {
        "status": "online",
        "service": "PilgrimAI Local Offline RAG API",
        "endpoints": {
            "chat": "POST /chat",
            "docs": "/docs"
        }
    }

@app.get("/health", tags=["Health"])
async def health():
    return {"status": "ok"}
