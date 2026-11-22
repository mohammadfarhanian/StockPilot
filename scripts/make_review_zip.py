"""Build a source-only independent-review ZIP without local data, models or caches.

Run from the repository root after locking dependencies. Review the resulting
file list before sharing; this is hygiene, not a substitute for human inspection.
"""
from __future__ import annotations

import argparse
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]
TOP_LEVEL_FILES = (
    ".gitignore", "AGENTS.md", "README.md", "app.py", "pyproject.toml", "uv.lock",
)
TOP_LEVEL_DIRS = (".github", "src", "scripts", "tests", "docs", "reports")
FORBIDDEN_PARTS = {
    ".git", ".venv", "__pycache__", ".pytest_cache", ".ruff_cache",
    ".mypy_cache", "htmlcov", "data", "artifacts",
}
FORBIDDEN_SUFFIXES = {".pyc", ".pyo", ".pem", ".p12", ".pfx", ".key", ".sqlite", ".sqlite3"}


def should_include(file: Path) -> bool:
    relative = file.relative_to(ROOT)
    if any(part in FORBIDDEN_PARTS or part.startswith(".env") for part in relative.parts):
        return False
    if file.suffix.lower() in FORBIDDEN_SUFFIXES or file.name.endswith(".log"):
        return False
    if file.is_symlink() or not file.is_file():
        return False
    return relative.parts[0] in TOP_LEVEL_DIRS or relative.as_posix() in TOP_LEVEL_FILES


def make_zip(destination: Path) -> list[str]:
    if not (ROOT / "uv.lock").is_file():
        raise FileNotFoundError("uv.lock is required for a reproducible reviewer archive; run uv lock")
    paths = [ROOT / name for name in TOP_LEVEL_FILES]
    for directory in TOP_LEVEL_DIRS:
        paths.extend((ROOT / directory).rglob("*"))
    included = sorted({p for p in paths if should_include(p)})
    destination = destination.expanduser().resolve()
    if not included:
        raise ValueError("No source files found")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(destination, "w", compression=ZIP_DEFLATED) as archive:
        for path in included:
            archive.write(path, arcname=f"stockpilot/{path.relative_to(ROOT).as_posix()}")
    return [p.relative_to(ROOT).as_posix() for p in included]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("StockPilot_Reviewer_Clean.zip"))
    args = parser.parse_args()
    included = make_zip(args.output)
    print(f"Reviewer ZIP: {args.output.expanduser().resolve()}")
    print(f"Source/evidence files included: {len(included)}")
    print("Excluded automatically: source workbook, processed data, local model binaries, caches, .env, and private keys")
    print("Inspect the ZIP contents before sharing; this does not approve portfolio publication.")


if __name__ == "__main__":
    main()
