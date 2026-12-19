"""/api/me/*: "My commute" backed by Geniffy (docs/API.md, DECISIONS D14). Plain string matching, no LLM."""
from __future__ import annotations

import re
from uuid import UUID

import psycopg
from fastapi import APIRouter, Depends, Query
from psycopg.rows import dict_row

from api import queries
from api.deps import get_conn, get_eta_model
from api.geniffy_client import get_geniffy, guarded, safe, space_id
from api.schemas import AskIn, AskOut, CommuteIn, CommuteOut

router = APIRouter(prefix="/api/me")
COMMUTE_LABELS = {"kind": "commute"}  # geniffy labels are name/value pairs, not a list
QUERY = "my bus route, stop and time"


def _has_phrase(text: str, phrase: str) -> bool:
    return re.search(rf"(?<!\w){re.escape(phrase)}(?!\w)", text, re.I) is not None


def _stop_score(text: str, name: str) -> int:
    """Longest leading run of the stop's words found as a phrase in the text; one word alone is too loose."""
    words = name.split()
    for k in range(len(words), 0, -1):
        if (k >= 2 or k == len(words)) and _has_phrase(text, " ".join(words[:k])):
            return k
    return 0


def match_commute(conn: psycopg.Connection, text: str) -> tuple[dict | None, dict | None, list[str]]:
    """(route score row, {stop_id, name}, hints). Route: whole-word route_short_name. Stop: prefer the route's
    own stops, best phrase match, ties to the earliest stop on the route."""
    scores = queries.routes(conn, "route_id", "asc", 0)["routes"]
    route = max((r for r in scores if r["short_name"] and _has_phrase(text, r["short_name"])),
                key=lambda r: len(r["short_name"]), default=None)
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute("""SELECT s.stop_id, s.stop_name AS name, rs.route_id, rs.stop_sequence
                       FROM gtfs_stops s LEFT JOIN route_stops rs USING (stop_id)""")
        rows = cur.fetchall()
    best = None
    for r in rows:
        k = _stop_score(text, r["name"])
        if not k:
            continue
        on = route is not None and r["route_id"] == route["route_id"]
        key = (on, k, -(r["stop_sequence"] or 0))
        if best is None or key > best[0]:
            best = (key, r)
    stop = {"stop_id": best[1]["stop_id"], "name": best[1]["name"]} if best else None
    hints = []
    if route is None:
        m = re.search(r"\b[A-Za-z]*\d+[A-Za-z]*\b", text)
        hints.append(f"Couldn't find route {m.group(0)} in our network" if m else "Couldn't find a route in this note")
    if stop is None:
        hints.append("Couldn't find the stop in our network")
    return route, stop, hints


@router.post("/commute")
@safe
def save_commute(body: CommuteIn, g=Depends(get_geniffy)) -> dict:
    guarded(lambda: g.space(space_id(body.rider_id)).memories.add(body.text, labels=COMMUTE_LABELS))
    return {"saved": True}


@router.get("/commute", response_model=CommuteOut)
@safe
def get_commute(rider_id: UUID, g=Depends(get_geniffy), conn: psycopg.Connection = Depends(get_conn)) -> dict:
    mem = g.space(space_id(rider_id))
    found = guarded(lambda: mem.search(QUERY, limit=5))
    out = {"memory_text": None, "source_line": None, "route": None, "stop": None, "arrivals": [], "hint": None}
    if not found:
        return out
    text = found[0].text
    ctx = guarded(lambda: mem.context(QUERY))
    lines = [ln for ln in ctx.splitlines() if ln.strip()] if "nothing stored" not in ctx else []
    out["memory_text"] = text
    out["source_line"] = next((ln for ln in lines if text in ln), lines[0] if lines else None)
    route, stop, hints = match_commute(conn, text)
    out |= {"route": route, "stop": stop, "hint": "; ".join(hints) or None}
    if route and stop:
        eta = queries.stop_eta(conn, stop["stop_id"], get_eta_model(conn))
        out["arrivals"] = [a for a in (eta or {}).get("arrivals", []) if a["route_id"] == route["route_id"]][:3]
    return out


@router.post("/ask", response_model=AskOut)
@safe
def ask(body: AskIn, g=Depends(get_geniffy)) -> dict:
    a = guarded(lambda: g.space(space_id(body.rider_id)).ask(body.question))
    return {"answer": a.answer, "message": a.message}


@router.delete("")
@safe
def forget(rider_id: UUID = Query(...), g=Depends(get_geniffy)) -> dict:
    guarded(lambda: g.forget_space(space_id(rider_id)))
    return {"forgotten": True}
