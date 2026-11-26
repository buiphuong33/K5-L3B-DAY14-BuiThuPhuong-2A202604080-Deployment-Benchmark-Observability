"""
Production AI Agent — Part 6 Final Project

Chạy:   uvicorn app.main:app --workers 2
Chấm:   python check_production_ready.py
"""
import json
import logging
import sys
import time
from contextlib import asynccontextmanager
from datetime import datetime, timezone

from fastapi import Depends, FastAPI, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from app.auth import verify_api_key
from app.config import settings
from app.cost_guard import check_budget, record_cost
from app.rate_limiter import check_rate_limit
from app.redis_client import redis_healthy
from utils.mock_llm import ask as llm_ask


# ──────────────────────────────────────────────────────────
# Structured logging (tiêu chí 10): mỗi dòng log của app là 1 JSON object
# ──────────────────────────────────────────────────────────
class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "ts": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
            "lvl": record.levelname,
            "logger": record.name,
            "event": record.getMessage(),
        }
        payload.update(getattr(record, "fields", {}))
        if record.exc_info:
            payload["exc"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False, default=str)


def _setup_logger() -> logging.Logger:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    log = logging.getLogger("agent")
    log.handlers = [handler]
    log.setLevel(settings.log_level)
    log.propagate = False
    return log


logger = _setup_logger()


def log_event(event: str, level: int = logging.INFO, **fields) -> None:
    logger.log(level, event, extra={"fields": fields})


# ──────────────────────────────────────────────────────────
# Lifecycle + graceful shutdown (tiêu chí 11)
#   Uvicorn tự bắt SIGTERM: ngừng nhận connection mới, chờ request đang chạy xong,
#   rồi chạy phần sau `yield` và thoát với exit code 0.
#   KHÔNG tự đăng ký signal handler cho SIGTERM để không đè handler của uvicorn.
# ──────────────────────────────────────────────────────────
STATE = {"ready": False, "started_at": time.time()}


@asynccontextmanager
async def lifespan(app: FastAPI):
    STATE["ready"] = True
    log_event("startup", environment=settings.environment, port=settings.port,
              redis_ok=redis_healthy())
    yield
    STATE["ready"] = False
    log_event("shutdown", uptime_s=round(time.time() - STATE["started_at"], 1))


app = FastAPI(title="Production AI Agent", version="1.0.0", lifespan=lifespan)


@app.middleware("http")
async def access_log(request: Request, call_next):
    start = time.perf_counter()
    status = 500
    try:
        response = await call_next(request)
        status = response.status_code
        return response
    finally:
        log_event("request", method=request.method, path=request.url.path, status=status,
                  ms=round((time.perf_counter() - start) * 1000, 2))


class AskRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=2000)
    user_id: str | None = Field(default=None, max_length=128)


# ──────────────────────────────────────────────────────────
# Health & readiness (tiêu chí 4, 5)
# ──────────────────────────────────────────────────────────
@app.get("/health")
def health():
    """Liveness: luôn 200 khi process còn chạy — KHÔNG phụ thuộc Redis."""
    return {
        "status": "ok",
        "uptime_seconds": round(time.time() - STATE["started_at"], 1),
        "environment": settings.environment,
    }


@app.get("/ready")
def ready():
    """Readiness: 503 khi đang tắt hoặc Redis không kết nối được."""
    redis_ok = redis_healthy()
    if not STATE["ready"] or not redis_ok:
        return JSONResponse(status_code=503,
                            content={"ready": False, "redis": "ok" if redis_ok else "down"})
    return {"ready": True, "redis": "ok"}


# ──────────────────────────────────────────────────────────
# Agent endpoint (tiêu chí 6, 7, 8)
# ──────────────────────────────────────────────────────────
@app.post("/ask")
def ask(body: AskRequest, api_key: str = Depends(verify_api_key)):
    check_rate_limit(api_key)      # 429 khi vượt RATE_LIMIT_PER_MINUTE
    check_budget()                 # 402 khi hết DAILY_BUDGET_USD — kiểm tra TRƯỚC khi gọi LLM

    answer = llm_ask(body.question)

    # Mock LLM không trả usage → ước lượng token theo số từ
    input_tokens = len(body.question.split()) * 2
    output_tokens = len(answer.split()) * 2
    cost = record_cost(input_tokens, output_tokens)

    log_event("ask", user_id=body.user_id, question_len=len(body.question),
              input_tokens=input_tokens, output_tokens=output_tokens, cost_usd=round(cost, 8))
    return {"question": body.question, "answer": answer}
