"""
Rate limiting (tiêu chí 7).

  • Mỗi API key tối đa RATE_LIMIT_PER_MINUTE request trong 60 giây (sliding window)
  • Vượt giới hạn → HTTP 429 kèm header Retry-After
  • State lưu trong Redis (sorted set, score = timestamp) → mọi worker / instance dùng chung
    và vẫn còn sau khi restart agent
"""
import hashlib
import time
import uuid

from fastapi import HTTPException

from app.config import settings
from app.redis_client import r

WINDOW_SECONDS = 60


def _redis_key(key: str) -> str:
    # Không đưa API key thô vào tên key Redis
    return "ratelimit:" + hashlib.sha256(key.encode()).hexdigest()[:16]


def check_rate_limit(key: str) -> None:
    now = time.time()
    zkey = _redis_key(key)
    limit = settings.rate_limit_per_minute

    # Một round-trip: bỏ request cũ ngoài cửa sổ rồi đếm
    pipe = r.pipeline()
    pipe.zremrangebyscore(zkey, 0, now - WINDOW_SECONDS)
    pipe.zcard(zkey)
    _, count = pipe.execute()

    if count >= limit:
        oldest = r.zrange(zkey, 0, 0, withscores=True)
        retry_after = int(oldest[0][1] + WINDOW_SECONDS - now) + 1 if oldest else WINDOW_SECONDS
        raise HTTPException(
            status_code=429,
            detail={"error": "Rate limit exceeded", "limit": limit, "window_seconds": WINDOW_SECONDS},
            headers={
                "Retry-After": str(max(retry_after, 1)),
                "X-RateLimit-Limit": str(limit),
                "X-RateLimit-Remaining": "0",
            },
        )

    pipe = r.pipeline()
    pipe.zadd(zkey, {f"{now:.6f}-{uuid.uuid4().hex[:8]}": now})
    pipe.expire(zkey, WINDOW_SECONDS + 1)
    pipe.execute()
