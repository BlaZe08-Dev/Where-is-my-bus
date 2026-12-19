# Step 9: My commute with Geniffy

## Geniffy 0.9.0 as inspected (`pip install geniffy` in the worker container)
- `Geniffy(api_key=None, *, base_url, timeout=60, max_retries=2, http_client, space, integration, region)`; `client.space(id)` returns a `Geniffy` bound to that space.
- `space.memories`: `add(text=None, *, url, messages, title, said_at, external_id, labels, session, timezone) -> Source`, `list`, `get`, `iter`, `delete`, `correct`, `add_file`, `add_many`.
- `space.search(q, *, limit=10, kind, labels) -> List[Memory]`. `Memory` fields: `id, text, kind, about, status, learned_at, said_at, date, source, quote, raw`.
- `space.context(question, *, limit=12, kind, with_sources=True, labels) -> str`.
- `space.ask(question, *, labels) -> Answer`. `Answer` fields: `question, answer, memories, message, clash, why`.
- `client.forget_space(space) -> dict`. Errors: `GeniffyError` base plus `AuthenticationError, RateLimitError, UsageLimitError, APIConnectionError, BadRequestError, InternalServerError, NotFoundError`.
- Used: `Memory.text`, `Answer.answer`, `Answer.message`.

## Built
`api/geniffy_client.py` (`get_geniffy`, error mapping to 503), `api/me.py` (4 endpoints + matching), schemas, config, `MyCommute` card, route-detail note, docs (API, FRONTEND, D14, BUILD_PLAN, PRD §7, README).

## Deviations / gaps
- Stop matching rule (API.md): the brief's whole-name match can't hit "Civil Lines" (stops are "Civil Lines School" etc.), so a stop matches on the longest leading run of its words (≥ 2 words) found in the text; the matched route's stops win.
- CORS now allows POST and DELETE (the browser uses the Vite proxy, so this is only for direct calls).
- Not run against real Geniffy: no key. Field names come from the installed package; behaviour of `context()` text format is per the brief.
- `.env` not read; `.env.example` gets `GENIFFY_API_KEY=`.
