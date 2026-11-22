"""Execute the actual M1 command against a small synthetic, clearly non-UCI panel."""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys

from test_leakage import panel_fixture


def test_train_command_run_with_fixture_and_fixed_holdout(tmp_path):
    root = Path(__file__).resolve().parents[1]
    input_panel = tmp_path / "synthetic_panel.csv"
    panel_fixture().to_csv(input_panel, index=False)
    env = os.environ.copy()
    env["PYTHONPATH"] = str(root / "src")
    result = subprocess.run([
        sys.executable, str(root / "scripts/train.py"),
        "--panel", str(input_panel), "--reports", str(tmp_path / "reports"),
        "--artifacts", str(tmp_path / "artifacts"),
        "--selection-weeks", "32", "--holdout-weeks", "8",
        "--high-volume", "1", "--intermittent", "1",
        "--origin-step", "8", "--iterations", "20",
    ], cwd=tmp_path, env=env, capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "FINAL HOLDOUT NOT OPENED" in result.stdout
    split = json.loads((tmp_path / "reports/split_manifest.json").read_text())
    assert len(split["input_panel_sha256"]) == 64
    artifact = json.loads((tmp_path / "artifacts/metadata.json").read_text())
    assert artifact["input_panel_sha256"] == split["input_panel_sha256"]
