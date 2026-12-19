"""Geniffy access for "My commute" (DECISIONS D14). A dependency so tests can replace it. The key is never logged."""
from __future__ import annotations

import geniffy
from fastapi import HTTPException

from worker.config import settings

NO_KEY = "My commute is off: no Geniffy key set"


def get_geniffy() -> geniffy.Geniffy:
    if not settings.GENIFFY_API_KEY:
        raise HTTPException(503, NO_KEY)
    return geniffy.Geniffy(settings.GENIFFY_API_KEY)


def space_id(rider_id) -> str:
    return f"bustruth-rider-{rider_id}"


def guarded(fn):
    """Run a Geniffy call; any Geniffy failure becomes a 503 with a short plain message (never a 500)."""
    try:
        return fn()
    except geniffy.RateLimitError:
        raise HTTPException(503, "Geniffy is busy. Try again in a minute.") from None
    except geniffy.UsageLimitError:
        raise HTTPException(503, "My commute has hit its usage limit for now.") from None
    except geniffy.AuthenticationError:
        raise HTTPException(503, "My commute is off: the Geniffy key was rejected.") from None
    except geniffy.GeniffyError:
        raise HTTPException(503, "My commute is unavailable right now. Try again later.") from None
