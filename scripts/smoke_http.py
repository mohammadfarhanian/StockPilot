"""Probe the live local API, validate response contracts and record source fingerprints."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import ProxyHandler, Request, build_opener


ROOT = Path(__file__).resolve().parents[1]


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for part in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(part)
    return digest.hexdigest()


def _json_or_detail(raw: bytes) -> dict:
    """Preserve non-JSON errors without crashing the diagnostic itself."""
    try:
        decoded = json.loads(raw)
    except (UnicodeDecodeError, json.JSONDecodeError):
        return {"detail": raw.decode("utf-8", errors="replace")[:1000] or "(empty response body)"}
    return decoded if isinstance(decoded, dict) else {"detail": f"Unexpected JSON type: {type(decoded).__name__}"}


def call(url: str, payload: dict | None = None) -> tuple[int, dict]:
    data = json.dumps(payload).encode() if payload is not None else None
    req = Request(url, data=data, headers={"Content-Type": "application/json"} if data else {},
                  method="POST" if data else "GET")
    host = urlsplit(url).hostname
    opener = build_opener(ProxyHandler({})) if host in {"127.0.0.1", "localhost", "::1"} else build_opener()
    try:
        with opener.open(req, timeout=30) as response:
            return response.status, _json_or_detail(response.read())
    except HTTPError as exc:
        return exc.code, _json_or_detail(exc.read())


def response_is_valid(check: str, status: int, expected: int, response: dict, sku: str, as_of_week: str) -> bool:
    """Status 200 alone is insufficient proof that the actual workflow returned data."""
    if status != expected:
        return False
    if check == "health":
        return response.get("status") == "ready" and response.get("as_of_week") == as_of_week
    if check == "valid_forecast":
        return (
            response.get("sku_id") == sku
            and response.get("as_of_week") == as_of_week
            and response.get("horizon_weeks") == 1
            and response.get("target_week") is not None
            and isinstance(response.get("selected_forecast_units"), (int, float))
            and response["selected_forecast_units"] >= 0
            and "observed" in str(response.get("target", "")).lower()
        )
    if check == "valid_simulation":
        demand = response.get("paired_demand_proxy_units")
        baseline = response.get("baseline_policy", {})
        selected = response.get("forecast_policy", {})
        return (
            isinstance(demand, list) and len(demand) == 4
            and "SIMULATION ONLY" in str(response.get("disclaimer", ""))
            and all(
                isinstance(policy, dict)
                and isinstance(policy.get("trajectory"), list)
                and len(policy["trajectory"]) == len(demand)
                and [row.get("demand_proxy_units") for row in policy["trajectory"]] == demand
                and isinstance(policy.get("hypothetical_costs", {}).get("total"), (int, float))
                for policy in (baseline, selected)
            )
        )
    return "detail" in response and response["detail"] is not None


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:8766")
    parser.add_argument("--metadata", type=Path, default=Path("artifacts/metadata.json"))
    parser.add_argument("--output", type=Path, default=Path("reports/http_smoke.json"))
    args = parser.parse_args()
    m = json.loads(args.metadata.read_text())
    if not m["eligible_skus_at_cutoff"]:
        raise ValueError("No SKU is eligible for service smoke test")
    sku = m["eligible_skus_at_cutoff"][0]
    common = {"sku_id": sku, "as_of_week": m["trained_through_week"], "horizon_weeks": 1}
    checks = [
        ("health", "/health", None, 200),
        ("valid_forecast", "/forecast", common, 200),
        ("valid_simulation", "/inventory-scenario", {**common, "weeks": 4, "opening_stock": 100}, 200),
        ("unknown_sku", "/forecast", {**common, "sku_id": "NO_SUCH_SKU"}, 404),
        ("negative_stock", "/inventory-scenario", {**common, "opening_stock": -1}, 422),
        ("unsupported_horizon", "/forecast", {**common, "horizon_weeks": 4}, 422),
    ]
    observed = []
    for name, endpoint, body, expected in checks:
        actual, response = call(args.base_url + endpoint, body)
        passed = response_is_valid(name, actual, expected, response, sku, common["as_of_week"])
        observed.append({"check": name, "status": actual, "expected": expected,
                         "pass": passed, "detail": response.get("detail") if not passed or actual >= 400 else None})
    report = {
        "endpoint": args.base_url,
        "checked_utc": datetime.now(timezone.utc).isoformat(),
        "sku_id": sku,
        "as_of_week": common["as_of_week"],
        "artifact_metadata_sha256": file_sha256(args.metadata),
        "model_sha256": file_sha256(args.metadata.parent / "model.cbm") if m["method"] == "catboost" else None,
        "api_source_sha256": file_sha256(ROOT / "src/stockpilot/api.py"),
        "service_source_sha256": file_sha256(ROOT / "src/stockpilot/service.py"),
        "checks": observed,
        "all_passed": len(observed) == 6 and all(item["pass"] for item in observed),
    }
    args.output.parent.mkdir(exist_ok=True, parents=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))
    if not report["all_passed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
