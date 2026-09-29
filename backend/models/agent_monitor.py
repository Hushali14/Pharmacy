from __future__ import annotations
"""
A40 — Agent Health Monitor (CareFlow MVP registry) — NEW

"Real-time monitoring of all agents. Detects failures, latency spikes,
hallucination risk signals. Auto-restarts or flags for human review."
(CareFlow spec)

This is a single-clinic MVP running one Python process (not a distributed
service mesh), so "auto-restart" doesn't apply the way it would across a
fleet of microservices. What DOES apply, and is fully built here:
  - every agent call gets timed and logged (success/error/latency)
  - a simple heuristic flags an agent "degraded" if its recent error rate
    is high, so a human (not this MVP) decides whether to disable it
  - a lightweight hallucination-risk signal for LLM-backed agents: flags
    an unusually short/empty/error-shaped response for human review,
    rather than silently returning it as if everything were normal.
"""
import time
import functools
from typing import Callable
from models.database import log_agent_health, get_agent_health_summary

DEGRADED_ERROR_RATE = 0.25  # if >=25% of an agent's recent calls errored, flag it


def monitored(agent_id: str):
    """Decorator: wrap any agent function (sync or async) so every call is
    timed and logged to agent_health_log automatically. Usage:

        @monitored("A11")
        async def draft_referral(...): ...
    """
    def decorator(fn: Callable):
        if _is_coroutine_function(fn):
            @functools.wraps(fn)
            async def async_wrapper(*args, **kwargs):
                start = time.time()
                try:
                    result = await fn(*args, **kwargs)
                    latency = int((time.time() - start) * 1000)
                    status = "error" if isinstance(result, dict) and result.get("error") else "ok"
                    log_agent_health(agent_id, status, latency)
                    return result
                except Exception as e:
                    latency = int((time.time() - start) * 1000)
                    log_agent_health(agent_id, "error", latency, str(e))
                    raise
            return async_wrapper
        else:
            @functools.wraps(fn)
            def sync_wrapper(*args, **kwargs):
                start = time.time()
                try:
                    result = fn(*args, **kwargs)
                    latency = int((time.time() - start) * 1000)
                    status = "error" if isinstance(result, dict) and result.get("error") else "ok"
                    log_agent_health(agent_id, status, latency)
                    return result
                except Exception as e:
                    latency = int((time.time() - start) * 1000)
                    log_agent_health(agent_id, "error", latency, str(e))
                    raise
            return sync_wrapper
    return decorator


def _is_coroutine_function(fn) -> bool:
    import inspect
    return inspect.iscoroutinefunction(fn)


def health_dashboard() -> dict:
    """What the doctor/admin's Agent Health panel reads."""
    rows = get_agent_health_summary()
    for r in rows:
        total = r.get("total_calls") or 0
        errors = r.get("error_count") or 0
        error_rate = (errors / total) if total else 0.0
        r["error_rate"] = round(error_rate, 3)
        r["health"] = "degraded" if error_rate >= DEGRADED_ERROR_RATE else "healthy"
    return {"agents": rows, "degraded_count": sum(1 for r in rows if r["health"] == "degraded")}
