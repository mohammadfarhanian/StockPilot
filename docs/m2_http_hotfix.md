# M2 HTTP smoke test diagnosis patch

This patch changes only `scripts/smoke_http.py` and adds a regression test. It does not touch the trained model, source data, inventory simulator, API, or dashboard.

## Why

The original smoke script assumed all HTTP errors contain JSON. A plain-text error (for instance `500 Internal Server Error` or `403 Forbidden`) raised a JSON parsing exception before the actual failed endpoint and status could be reported.

## Fix

- Bypass environment HTTP/HTTPS proxies when calling `127.0.0.1`, `localhost`, or `::1`. Other destinations keep the normal proxy behavior.
- Record plain-text and empty response bodies as a diagnostic `detail` string instead of crashing during parsing.
- Write `reports/http_smoke.json` and return a nonzero exit status when any check fails.
- Add three regression tests for non-JSON errors, JSON errors, and normal JSON responses.

## Recheck

Keep `uv run uvicorn stockpilot.api:app --host 127.0.0.1 --port 8766` running in terminal 1.

```bash
cd ~/mohammad/stockpilot
uv run pytest -q
uv run python scripts/smoke_http.py
```

Six checks should pass. If one fails, paste the JSON output and the API terminal traceback; a plain-text `Internal Server Error` indicates an application-side exception and must not be marked verified.

The API root `/` returning 404 is normal because the service defines `/health`, `/forecast`, `/inventory-scenario`, and built-in Swagger docs at `/docs`, not a root homepage. The Streamlit app runs separately, usually at http://localhost:8501.
