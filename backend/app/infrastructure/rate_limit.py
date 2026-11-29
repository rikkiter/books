import math
import uuid

from redis.asyncio import Redis
from redis.exceptions import RedisError

from app.core.errors import BusinessError

# Redis TIME gives one clock to all workers. Remove, check, add and TTL are atomic.
SLIDING_WINDOW = """
local t = redis.call('TIME')
local now = t[1] * 1000 + math.floor(t[2] / 1000)
local window = tonumber(ARGV[1])
local limit = tonumber(ARGV[2])
redis.call('ZREMRANGEBYSCORE', KEYS[1], '-inf', now - window)
if redis.call('ZCARD', KEYS[1]) >= limit then
  local first = redis.call('ZRANGE', KEYS[1], 0, 0, 'WITHSCORES')
  return math.max(1, tonumber(first[2]) + window - now)
end
redis.call('ZADD', KEYS[1], now, ARGV[3])
redis.call('PEXPIRE', KEYS[1], window)
return 0
"""


class RateLimiter:
    def __init__(self, redis: Redis, window_seconds: int) -> None:
        self.redis = redis
        self.window_ms = window_seconds * 1000

    async def check(self, group: str, identity: str, limit: int) -> None:
        try:
            delay = await self.redis.eval(
                SLIDING_WINDOW,
                1,
                f"rate:{group}:{identity}",
                self.window_ms,
                limit,
                uuid.uuid4().hex,
            )
        except (RedisError, OSError) as exc:
            raise BusinessError(
                "RATE_LIMITER_UNAVAILABLE", "Ограничитель запросов недоступен.", 503
            ) from exc
        if delay:
            raise BusinessError(
                "RATE_LIMITED",
                "Слишком много запросов.",
                429,
                retry_after=math.ceil(int(delay) / 1000),
            )
