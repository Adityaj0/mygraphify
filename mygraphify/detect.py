"""Corpus detection: walk a directory and categorize files by type."""

from pathlib import Path

CODE_EXTS = {".py", ".js", ".jsx", ".mjs", ".ts", ".tsx"}
DOC_EXTS = {".md", ".txt", ".rst"}

IGNORE_DIRS = {
    ".git", "node_modules", "__pycache__", ".venv", "venv",
    "dist", "build", "target", "graphify-out",
}

# Files above this size are almost always generated/vendored code (data
# tables, huge generated construct classes, bundled output) rather than
# hand-written logic — walking their AST costs a lot for near-zero graph
# value, so they're skipped rather than blowing up time/memory.
MAX_CODE_FILE_BYTES = 500_000


def detect(root: Path) -> dict:
    root = root.resolve()
    files: dict[str, list[str]] = {"code": [], "document": []}
    skipped_large: list[str] = []
    total_words = 0

    for path in root.rglob("*"):
        if not path.is_file():
            continue
        if any(part in IGNORE_DIRS for part in path.parts):
            continue

        name = path.name.lower()
        if name.endswith(".d.ts"):
            continue

        suffix = path.suffix.lower()
        if suffix in CODE_EXTS:
            try:
                size = path.stat().st_size
            except OSError:
                continue
            if size > MAX_CODE_FILE_BYTES:
                skipped_large.append(str(path))
                continue
            files["code"].append(str(path))
        elif suffix in DOC_EXTS:
            files["document"].append(str(path))
            try:
                total_words += len(path.read_text(errors="ignore").split())
            except OSError:
                pass

    total_files = sum(len(v) for v in files.values())
    return {
        "scan_root": str(root),
        "files": files,
        "total_files": total_files,
        "total_words": total_words,
        "skipped_large": skipped_large,
    }
