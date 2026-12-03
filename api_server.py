"""
LLMNDFR Testbed — LLM API Server  (api_server.py)
==================================================
Wraps a local Ollama instance with three layers of forensic logging:
  1. Structured JSON application log  → evidence/application.jsonl
  2. Append-only SQLite prompt log    → evidence/prompt_log.db
  3. Per-entry SHA-256 hash field     → stored in every DB row

Run with:
    uvicorn api_server:app --host 0.0.0.0 --port 8000 --reload
"""

import hashlib
import json
import logging
import sqlite3
import time
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path

import httpx
from fastapi import FastAPI, Request
from pydantic import BaseModel

# ── Evidence output paths ─────────────────────────────────────────────────────
EVIDENCE_DIR = Path("evidence")
EVIDENCE_DIR.mkdir(exist_ok=True)

DB_PATH    = EVIDENCE_DIR / "prompt_log.db"
LOG_PATH   = EVIDENCE_DIR / "application.jsonl"

# ── Structured JSON logger ────────────────────────────────────────────────────
class _JsonFileHandler(logging.FileHandler):
    """Writes one JSON object per log record — machine-readable, grep-able."""
    def emit(self, record):
        base = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level":     record.levelname,
            "logger":    record.name,
            "message":   record.getMessage(),
        }
        # Merge any extra= kwargs the caller passed
        skip = set(logging.LogRecord(
            "", 0, "", 0, "", (), None).__dict__.keys()) | {
            "message", "asctime", "exc_info", "exc_text", "stack_info", "taskName"
        }
        extra = {k: v for k, v in record.__dict__.items() if k not in skip}
        if extra:
            base["extra"] = extra
        self.stream.write(json.dumps(base) + "\n")
        self.stream.flush()

_logger = logging.getLogger("llmndfr")
_logger.setLevel(logging.INFO)
_logger.addHandler(_JsonFileHandler(LOG_PATH, mode="a", encoding="utf-8"))

# ── SQLite prompt log ─────────────────────────────────────────────────────────
_CREATE_TABLE = """
CREATE TABLE IF NOT EXISTS prompt_log (
    id              TEXT PRIMARY KEY,
    session_id      TEXT NOT NULL,
    timestamp_utc   TEXT NOT NULL,
    client_ip       TEXT,
    prompt_text     TEXT NOT NULL,
    prompt_hash     TEXT NOT NULL,
    completion_text TEXT,
    completion_hash TEXT,
    model           TEXT,
    duration_ms     INTEGER,
    status          TEXT
)
"""

def _init_db() -> None:
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute(_CREATE_TABLE)
        conn.commit()

def _log_prompt(*, session_id: str, client_ip: str,
                prompt: str, completion: str,
                model: str, duration_ms: int, status: str) -> tuple[str, str]:
    record_id       = str(uuid.uuid4())
    timestamp_utc   = datetime.now(timezone.utc).isoformat()
    prompt_hash     = hashlib.sha256(prompt.encode()).hexdigest()
    completion_hash = hashlib.sha256(completion.encode()).hexdigest()
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute(
            "INSERT INTO prompt_log VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (record_id, session_id, timestamp_utc, client_ip,
             prompt, prompt_hash, completion, completion_hash,
             model, duration_ms, status)
        )
        conn.commit()
    return record_id, timestamp_utc

# ── FastAPI application ───────────────────────────────────────────────────────
@asynccontextmanager
async def _lifespan(app: FastAPI):
    _init_db()
    _logger.info("Server started", extra={"event": "server_start",
                                           "db_path": str(DB_PATH),
                                           "log_path": str(LOG_PATH)})
    yield
    _logger.info("Server stopped", extra={"event": "server_stop"})

app = FastAPI(title="LLMNDFR Testbed LLM API", version="1.0", lifespan=_lifespan)

OLLAMA_URL     = "http://localhost:11434/api/generate"
DEFAULT_MODEL  = "llama3.2"

class ChatRequest(BaseModel):
    prompt:     str
    model:      str = DEFAULT_MODEL
    session_id: str = ""


@app.post("/chat")
async def chat(req: ChatRequest, request: Request):
    """
    Main endpoint.  Every call is logged to both the JSON application log
    and the SQLite prompt_log table before the response is returned.
    """
    session_id = req.session_id or str(uuid.uuid4())
    client_ip  = request.client.host
    t0 = time.monotonic()

    _logger.info("Prompt received", extra={
        "event":       "prompt_received",
        "session_id":  session_id,
        "client_ip":   client_ip,
        "prompt_hash": hashlib.sha256(req.prompt.encode()).hexdigest(),
        "model":       req.model,
    })

    async with httpx.AsyncClient(timeout=120) as client:
        try:
            resp = await client.post(OLLAMA_URL, json={
                "model":  req.model,
                "prompt": req.prompt,
                "stream": False,
            })
            resp.raise_for_status()
            completion = resp.json().get("response", "")
            status = "success"
        except Exception as exc:
            completion = ""
            status = f"error:{type(exc).__name__}:{exc}"
            _logger.warning("Ollama call failed", extra={
                "event":      "ollama_error",
                "session_id": session_id,
                "error":      str(exc),
            })

    duration_ms = int((time.monotonic() - t0) * 1000)
    record_id, timestamp_utc = _log_prompt(
        session_id=session_id, client_ip=client_ip,
        prompt=req.prompt, completion=completion,
        model=req.model, duration_ms=duration_ms, status=status,
    )

    _logger.info("Completion returned", extra={
        "event":           "completion_returned",
        "record_id":       record_id,
        "session_id":      session_id,
        "duration_ms":     duration_ms,
        "completion_hash": hashlib.sha256(completion.encode()).hexdigest(),
        "status":          status,
    })

    return {
        "record_id":     record_id,
        "session_id":    session_id,
        "timestamp_utc": timestamp_utc,
        "completion":    completion,
        "duration_ms":   duration_ms,
        "status":        status,
    }


@app.get("/health")
async def health():
    return {"status": "ok", "timestamp": datetime.now(timezone.utc).isoformat()}
