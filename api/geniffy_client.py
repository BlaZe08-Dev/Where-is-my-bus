"""Geniffy access for "My commute" (DECISIONS D14). A dependency so tests can replace it. The key is never logged."""
from __future__ import annotations

import functools
import logging

import geniffy
import httpx
from fastapi import HTTPException

from worker.config import settings

log = logging.getLogger("bustruth.me")
NO_KEY = "My commute is off: no Geniffy key set"
GENIFFY_TIMEOUT_S = 10.0


def get_geniffy() -> geniffy.Geniffy:
    if not settings.GENIFFY_API_KEY:
        raise HTTPException(503, NO_KEY)
    return geniffy.Geniffy(settings.GENIFFY_API_KEY, timeout=GENIFFY_TIMEOUT_S)


def space_id(rider_id) -> str:
    return f"bustruth-rider-{rider_id}"


def guarded(fn):
    """Run a Geniffy call; any Geniffy failure becomes a 503 with a short plain message (never a 500)."""
    try:
        return fn()
    except (httpx.TimeoutException, TimeoutError):
        raise HTTPException(503, "My commute timed out waiting for Geniffy. Try again in a moment.") from None
    except geniffy.RateLimitError:
        raise HTTPException(503, "Geniffy is busy. Try again in a minute.") from None
    except geniffy.UsageLimitError:
        raise HTTPException(503, "My commute has hit its usage limit for now.") from None
    except geniffy.AuthenticationError:
        raise HTTPException(503, "My commute is off: the Geniffy key was rejected.") from None
    except geniffy.GeniffyError:
        raise HTTPException(503, "My commute is unavailable right now. Try again later.") from None


def safe(handler):
    """Any unexpected error in a /api/me/* handler becomes a logged 503, never a 500."""
    @functools.wraps(handler)
    def wrapper(*a, **kw):
        try:
            return handler(*a, **kw)
        except HTTPException:
            raise
        except Exception:
            log.exception("My commute failed in %s", handler.__name__)
            raise HTTPException(503, "My commute hit a problem. Try again later.") from None
    return wrapper
