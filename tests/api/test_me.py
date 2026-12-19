"""/api/me/* with Geniffy fully mocked (no network). Matching runs on the two_days fixture (route 867, Civil Lines)."""
from __future__ import annotations

import dataclasses
from datetime import date
from types import SimpleNamespace
from uuid import uuid4

import geniffy
import httpx
import pytest
from fastapi.testclient import TestClient

from api import deps, geniffy_client, me, queries
from api.main import app
from worker.timeutil import ts_at

pytestmark = pytest.mark.slow
RID = str(uuid4())


class FakeSpace:
    def __init__(self, store, fail=None):
        self.store, self.fail = store, fail
        self.memories = SimpleNamespace(add=self._add, list=self._list)

    def _add(self, text, **kw):
        self._boom()
        assert isinstance(kw.get("labels"), dict), "real geniffy does dict(labels): a list raises ValueError"
        self.store.append((text, kw))

    def _list(self, limit=50, **_kw):
        self._boom()
        return SimpleNamespace(memories=[SimpleNamespace(text=t) for t, _ in self.store][:limit], total=len(self.store))

    def _boom(self):
        if self.fail:
            raise self.fail

    def search(self, q, limit=5):
        self._boom()
        return [SimpleNamespace(text=t) for t, _ in self.store][:limit]

    def context(self, q):
        return "\n".join(f"{t} [note, 2026-10-05]" for t, _ in self.store) or "There is nothing stored about this yet."

    def ask(self, q):
        self._boom()
        return SimpleNamespace(answer="You take 867 from Civil Lines." if self.store else None,
                               message=None if self.store else "Nothing stored yet.")


class FakeGeniffy:
    def __init__(self, fail=None):
        self.store, self.fail, self.forgotten, self.spaces = [], fail, [], []

    def space(self, sid):
        self.spaces.append(sid)
        return FakeSpace(self.store, self.fail)

    def forget_space(self, sid):
        if self.fail:
            raise self.fail
        self.forgotten.append(sid)
        self.store.clear()


@pytest.fixture
def env(two_days):
    fake = FakeGeniffy()
    me.rate_limiter.reset()
    deps.cache._d.clear()
    deps._model = None
    app.dependency_overrides[deps.get_conn] = lambda: two_days
    app.dependency_overrides[geniffy_client.get_geniffy] = lambda: fake
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(queries, "_now", lambda: ts_at(date(2026, 12, 17), 9 * 3600))
        yield TestClient(app), fake
    app.dependency_overrides.clear()
    me.rate_limiter.reset()
    two_days.rollback()


def test_add_search_ask_forget(env):
    c, fake = env
    t = "867 from Civil Lines around 8:10 on weekdays"
    assert c.post("/api/me/commute", json={"rider_id": RID, "text": t}).json() == {"saved": True}
    assert fake.store == [(t, {"labels": {"kind": "commute"}})] and fake.spaces[-1] == f"bustruth-rider-{RID}"
    j = c.get(f"/api/me/commute?rider_id={RID}").json()
    assert j["memory_text"] == t and "[note, 2026-10-05]" in j["source_line"]
    assert j["route"]["short_name"] == "867" and j["stop"]["name"].startswith("Civil Lines") and j["hint"] is None
    assert len(j["arrivals"]) <= 3 and all(a["route_short_name"] == "867" for a in j["arrivals"])
    assert c.post("/api/me/ask", json={"rider_id": RID, "question": "What do you remember?"}).json()["answer"]
    assert c.delete(f"/api/me?rider_id={RID}").json() == {"forgotten": True}
    assert fake.forgotten == [f"bustruth-rider-{RID}"]
    assert c.get(f"/api/me/commute?rider_id={RID}").json()["memory_text"] is None


def test_unknown_route_hint(env):
    c, fake = env
    fake.store.append(("999 from Civil Lines at 9", {}))
    j = c.get(f"/api/me/commute?rider_id={RID}").json()
    assert j["route"] is None and j["arrivals"] == [] and j["stop"] is not None
    assert j["hint"] == "Couldn't find route 999 in our network"


def test_errors_are_503_and_bad_input_400(env):
    c, fake = env
    fake.fail = geniffy.RateLimitError("slow down")
    assert c.get(f"/api/me/commute?rider_id={RID}").status_code == 503
    assert c.post("/api/me/ask", json={"rider_id": RID, "question": "x"}).status_code == 503
    assert c.get("/api/me/commute?rider_id=not-a-uuid").status_code == 400
    assert c.post("/api/me/commute", json={"rider_id": "bad", "text": "867"}).status_code == 400
    assert c.post("/api/me/ask", json={"rider_id": "bad", "question": "hi"}).status_code == 400
    assert c.delete("/api/me?rider_id=bad").status_code == 400
    assert c.post("/api/me/commute", json={"rider_id": RID, "text": "x" * 301}).status_code == 400
    assert c.post("/api/me/commute", json={"rider_id": RID, "text": "   "}).status_code == 400
    assert c.post("/api/me/ask", json={"rider_id": RID, "question": ""}).status_code == 400
    assert c.post("/api/me/ask", json={"rider_id": RID, "question": "x" * 301}).status_code == 400


def test_ip_rate_limit_uses_xff(env):
    c, _ = env
    headers = {"X-Forwarded-For": "203.0.113.10, 10.0.0.1"}
    for _ in range(me.IP_LIMIT):
        assert c.get(f"/api/me/commute?rider_id={RID}", headers=headers).status_code == 200
    r = c.get(f"/api/me/commute?rider_id={RID}", headers=headers)
    assert r.status_code == 429 and "Too many requests" in r.json()["detail"]
    # Different client IP is not blocked
    assert c.get(f"/api/me/commute?rider_id={RID}", headers={"X-Forwarded-For": "203.0.113.11"}).status_code == 200


def test_rider_save_and_ask_rate_limits(env):
    c, _ = env
    for i in range(me.SAVE_LIMIT):
        r = c.post("/api/me/commute", json={"rider_id": RID, "text": f"note {i}"},
                   headers={"X-Forwarded-For": f"198.51.100.{i}"})
        assert r.status_code == 200
    r = c.post("/api/me/commute", json={"rider_id": RID, "text": "one too many"},
               headers={"X-Forwarded-For": "198.51.100.99"})
    assert r.status_code == 429 and "Too many commute saves" in r.json()["detail"]

    for i in range(me.ASK_LIMIT):
        r = c.post("/api/me/ask", json={"rider_id": RID, "question": f"q {i}"},
                   headers={"X-Forwarded-For": f"198.51.101.{i}"})
        assert r.status_code == 200
    r = c.post("/api/me/ask", json={"rider_id": RID, "question": "one too many"},
               headers={"X-Forwarded-For": "198.51.101.99"})
    assert r.status_code == 429 and "Too many questions" in r.json()["detail"]


def test_memory_cap_refuses_past_20(env):
    c, fake = env
    fake.store.extend([(f"note {i}", {}) for i in range(me.MAX_MEMORIES)])
    r = c.post("/api/me/commute", json={"rider_id": RID, "text": "867 from Civil Lines"})
    assert r.status_code == 400 and "Forget me" in r.json()["detail"]


def test_geniffy_timeout_returns_503(env, monkeypatch):
    c, fake = env
    fake.fail = httpx.ReadTimeout("timed out")
    r = c.get(f"/api/me/commute?rider_id={RID}")
    assert r.status_code == 503 and "timed out" in r.json()["detail"].lower()

    monkeypatch.setattr(geniffy_client, "settings", dataclasses.replace(geniffy_client.settings, GENIFFY_API_KEY="test-key"))
    client = geniffy_client.get_geniffy()
    assert client._timeout == geniffy_client.GENIFFY_TIMEOUT_S == 10.0


def test_missing_key_is_503(two_days, monkeypatch):
    me.rate_limiter.reset()
    monkeypatch.setattr(geniffy_client, "settings", dataclasses.replace(geniffy_client.settings, GENIFFY_API_KEY=""))
    r = TestClient(app).get(f"/api/me/commute?rider_id={RID}")
    assert r.status_code == 503 and r.json()["detail"] == "My commute is off: no Geniffy key set"


def test_unexpected_error_is_503_not_500(env):
    c, fake = env
    fake.fail = ValueError("boom")
    c = TestClient(app, raise_server_exceptions=False)
    assert c.post("/api/me/commute", json={"rider_id": RID, "text": "867 from Civil Lines"}).status_code == 503
    assert c.get(f"/api/me/commute?rider_id={RID}").status_code == 503
