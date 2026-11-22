"""Run local acceptance checks and report actual evidence, never infer release sign-off."""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import platform
from pathlib import Path
import subprocess
import sys


def load(path: Path) -> dict:
    return json.loads(path.read_text())


def digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    reports = root / "reports"
    reports.mkdir(parents=True, exist_ok=True)
    tests = subprocess.run([sys.executable, "-m", "pytest", "-q"],
                           cwd=root, capture_output=True, text=True)
    (reports / "m3_pytest.txt").write_text(tests.stdout + tests.stderr)
    files = {
        "source": reports / "source_ledger.json",
        "invoice": reports / "invoice_audit.json",
        "panel_profile": reports / "panel_profile.json",
        "m0_reconciliation": reports / "m0_reconciliation.json",
        "development": reports / "forecast_metrics_dev.json",
        "population_audit": reports / "evaluation_population_audit.json",
        "splits": reports / "split_manifest.json",
        "holdout": reports / "holdout_metrics.json",
        "http": reports / "http_smoke.json",
        "simulation": reports / "simulator_example.json",
        "model_metadata": root / "artifacts" / "metadata.json",
        "lockfile": root / "uv.lock",
        "case_study": root / "docs" / "case_study.md",
    }
    missing = [name for name, path in files.items() if not path.is_file()]
    problems = []
    if tests.returncode != 0:
        problems.append("pytest failed; see reports/m3_pytest.txt")
    if missing:
        problems.append("missing evidence: " + ", ".join(missing))
    try:
        if not missing:
            model = load(files["model_metadata"])
            hold = load(files["holdout"])
            smoke = load(files["http"])
            ledger = load(files["source"])
            split = load(files["splits"])
            panel = root / "data/processed/sku_week_panel.csv"
            raw = root / "data/raw/online_retail_II.xlsx"
            if not panel.is_file() or not raw.is_file():
                problems.append("raw UCI workbook or prepared panel unavailable")
            else:
                if model.get("input_panel_sha256") != digest(panel):
                    problems.append("current panel differs from training metadata")
                if ledger.get("local_workbook_sha256") != digest(raw):
                    problems.append("raw workbook differs from recorded original source")
            if hold.get("panel_sha256") != model.get("input_panel_sha256"):
                problems.append("holdout and model input panel digests disagree")
            if hold.get("artifact_metadata_sha256") != digest(files["model_metadata"]):
                problems.append("holdout was evaluated against different model metadata")
            if hold.get("model_sha256") is not None and hold.get("model_sha256") != digest(root / "artifacts/model.cbm"):
                problems.append("holdout model binary changed")
            if hold.get("selected_method_frozen_on_development") != model.get("method"):
                problems.append("holdout model selection differs from frozen artifact")
            if hold.get("first_target_week") != split.get("first_holdout_week"):
                problems.append("holdout calendar differs from original dev split")
            if not smoke.get("all_passed") or len(smoke.get("checks", [])) != 6 or not all(c.get("pass") for c in smoke["checks"]):
                problems.append("six real HTTP checks have not all passed")
            if smoke.get("as_of_week") != model.get("trained_through_week"):
                problems.append("HTTP smoke is not for the current frozen cutoff")
            # A prior successful HTTP status-only report is not proof of current code.
            # The smoke script records the actual API/service and model identities.
            if smoke.get("artifact_metadata_sha256") != digest(files["model_metadata"]):
                problems.append("HTTP smoke refers to different trained metadata; rerun smoke_http.py")
            expected_model_hash = digest(root / "artifacts/model.cbm") if model.get("method") == "catboost" else None
            if smoke.get("model_sha256") != expected_model_hash:
                problems.append("HTTP smoke refers to different model; rerun smoke_http.py")
            for key, source in (
                ("api_source_sha256", root / "src/stockpilot/api.py"),
                ("service_source_sha256", root / "src/stockpilot/service.py"),
            ):
                if smoke.get(key) != digest(source):
                    problems.append(f"HTTP smoke is stale for {source.name}; rerun smoke_http.py")
            # Guard against a stale/inaccurate buyer-facing simulation example.
            simulation = load(files["simulation"])
            try:
                expected = (
                    f"baseline cost **{float(simulation['baseline_policy']['hypothetical_costs']['total']):,.2f}** "
                    f"and selected-policy cost **{float(simulation['forecast_policy']['hypothetical_costs']['total']):,.2f}**"
                )
                case_study_text = files["case_study"].read_text()
                if expected not in case_study_text:
                    problems.append("case study simulation costs do not match saved real-source example; regenerate case study")
            except (KeyError, TypeError, ValueError) as exc:
                problems.append(f"simulator example missing expected nested cost evidence: {exc}")
    except (OSError, ValueError, KeyError) as exc:
        problems.append(f"Malformed/inconsistent acceptance evidence: {exc}")
    status = "LOCAL_CHECKS_PASSED" if not problems else "BLOCKED"
    report = [
        "# StockPilot M3 — local engineering acceptance",
        "",
        f"- Generated UTC: {datetime.now(timezone.utc).isoformat()}",
        f"- OS: {platform.platform()}",
        f"- Python: {platform.python_version()}",
        f"- Result: **{status}**",
        f"- Pytest command: `{sys.executable} -m pytest -q` — {'PASS' if tests.returncode == 0 else 'FAIL'}",
        "- Source/holdout/model/HTTP evidence checked against saved local files",
        "- HTTP smoke contract and API/service/model fingerprints checked against the current files",
        "- Full UCI results were generated on the local owner machine, not in fixture-only CI",
        "- No claim of `ENGINEERING_VERIFIED` until independent clean run",
        "- No claim of `PORTFOLIO_READY` until owner scope, rights, demo and publication approval",
        "- Human Streamlit review: owner reported OK in conversation (no independent screenshot evidence in this report)",
        "- GitHub CI: not run or verified at this stage",
        "",
        "## Issues blocking local acceptance",
        "",
    ]
    report += [f"- {p}" for p in problems] if problems else ["- None found in the checks performed (independent review still required)"]
    report += [
        "", "## Known qualifications", "",
        "- Exact duplicate invoice rows retained; source linkage unresolved",
        "- Product activity/zero weeks are inferred, not observed inventory",
        "- Historical observed-sales targets are not latent demand",
        "- The intermittent evaluation population is limited and may perform poorly",
        "- Calibration interval has no future coverage guarantee",
        "- All inventory costs and policy outcomes are hypothetical",
        "- Unvalidated dependency deprecation warnings, if any, are documented by pytest output",
        "", "## Next review", "",
        "Independent friend: run from clean extracted directory using the provided UCI acquisition and locked dependencies,",
        "trace one invoice-to-week row, check the untouched holdout and paired stock ledger, and review the UI.",
        "Stop-ship if leakage, accounting imbalance, false real-impact claims, or broken API paths are found.",
        "",
    ]
    (reports / "acceptance.md").write_text("\n".join(report))
    print(f"{status}. Evidence: reports/acceptance.md and reports/m3_pytest.txt")
    if problems:
        for problem in problems:
            print("BLOCKER:", problem)
        raise SystemExit(1)


if __name__ == "__main__":
    main()
