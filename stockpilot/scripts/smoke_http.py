"""Probe a real localhost StockPilot API process; save genuine response codes."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen


def call(url: str, payload: dict | None = None) -> tuple[int, dict]:
    data = json.dumps(payload).encode() if payload is not None else None
    req = Request(url, data=data, headers={"Content-Type": "application/json"} if data else {},
                  method="POST" if data else "GET")
    try:
        with urlopen(req, timeout=15) as response:
            return response.status, json.loads(response.read())
    except HTTPError as exc:
        return exc.code, json.loads(exc.read())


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
        observed.append({"check": name, "status": actual, "expected": expected,
                         "pass": actual == expected, "detail": response.get("detail")})
    report = {"endpoint": args.base_url, "sku_id": sku, "as_of_week": common["as_of_week"],
              "checks": observed, "all_passed": all(item["pass"] for item in observed)}
    args.output.parent.mkdir(exist_ok=True, parents=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))
    if not report["all_passed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
