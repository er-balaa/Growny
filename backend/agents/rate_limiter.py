"""
Rate Limiter — In-memory sliding window per user
=================================================
Tracks how many requests each user has made in the last N seconds.
No Redis needed — fits Growny's single-process deployment on Render.

Limits (configurable via env):
  RATE_LIMIT_REQUESTS  — max requests per window   (default: 20)
  RATE_LIMIT_WINDOW    — window size in seconds     (default: 60)
  RATE_LIMIT_BURST     — max consecutive blocked    (default: 5)
                         before a longer cooldown kicks in

Usage:
    from agents.rate_limiter import check_rate_limit

    allowed, reason = check_rate_limit(user_id)
    if not allowed:
        return {"reply": reason, "action_type": "RATE_LIMITED", "data": None}
"""

import os
import time
from collections import defaultdict, deque

# ── Config ────────────────────────────────────────────────────────────────────

_MAX_REQUESTS = int(os.getenv("RATE_LIMIT_REQUESTS", 20))   # requests per window
_WINDOW_SEC   = int(os.getenv("RATE_LIMIT_WINDOW",   60))   # seconds
_BURST_LIMIT  = int(os.getenv("RATE_LIMIT_BURST",    5))    # consecutive blocks → cooldown
_COOLDOWN_SEC = int(os.getenv("RATE_LIMIT_COOLDOWN", 300))  # 5 min cooldown

# ── State (in-memory, per process) ────────────────────────────────────────────

# user_id → deque of timestamps (float) within the current window
_request_log: dict[str, deque] = defaultdict(deque)

# user_id → consecutive block count
_block_count: dict[str, int] = defaultdict(int)

# user_id → cooldown expiry timestamp
_cooldown_until: dict[str, float] = {}


# ── Public API ────────────────────────────────────────────────────────────────

def check_rate_limit(user_id: str) -> tuple[bool, str]:
    """
    Check whether user_id is within their rate limit.

    Returns:
        (True,  "")       — allow the request
        (False, reason)   — block, return reason to the user
    """
    now = time.time()

    # 1. Cooldown check — user hit burst limit earlier
    cooldown_exp = _cooldown_until.get(user_id, 0)
    if now < cooldown_exp:
        remaining = int(cooldown_exp - now)
        print(f"[RateLimit] {user_id} in cooldown — {remaining}s left")
        return False, (
            f"You have sent too many messages. Please wait {remaining} seconds before trying again."
        )

    # 2. Sliding window — evict timestamps older than the window
    log = _request_log[user_id]
    while log and log[0] < now - _WINDOW_SEC:
        log.popleft()

    # 3. Limit check
    if len(log) >= _MAX_REQUESTS:
        _block_count[user_id] += 1
        print(f"[RateLimit] {user_id} exceeded limit — block #{_block_count[user_id]}")

        # Burst protection — repeated violations → extended cooldown
        if _block_count[user_id] >= _BURST_LIMIT:
            _cooldown_until[user_id] = now + _COOLDOWN_SEC
            _block_count[user_id]    = 0
            _request_log[user_id].clear()
            return False, (
                f"Too many requests. You are on a {_COOLDOWN_SEC // 60}-minute cooldown."
            )

        return False, (
            f"Rate limit reached. You have sent {_MAX_REQUESTS} messages in {_WINDOW_SEC} seconds. "
            "Please wait a moment."
        )

    # 4. Allow — record timestamp, reset block streak
    log.append(now)
    _block_count[user_id] = 0
    return True, ""
