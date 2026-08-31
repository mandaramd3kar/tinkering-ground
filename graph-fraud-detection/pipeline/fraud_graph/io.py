from __future__ import annotations

import hashlib
import json
import os
import shutil
from pathlib import Path
from typing import Any


def safe_prepare_output(path: str | Path, *, overwrite: bool, project_root: Path) -> Path:
    output = Path(path).resolve()
    root = project_root.resolve()
    if output == root or root not in output.parents:
        raise ValueError(f"Output must be a child of project root: {root}")
    if output.exists():
        if not overwrite:
            raise FileExistsError(f"Output already exists: {output}")
        shutil.rmtree(output)
    output.mkdir(parents=True, exist_ok=False)
    return output


def write_json(path: str | Path, value: Any) -> None:
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_suffix(destination.suffix + ".tmp")
    temporary.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(temporary, destination)


def sha256_file(path: str | Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def sha256_tree(root: str | Path) -> list[dict[str, Any]]:
    base = Path(root).resolve()
    records = []
    for path in sorted(item for item in base.rglob("*") if item.is_file()):
        records.append(
            {
                "path": path.relative_to(base).as_posix(),
                "bytes": path.stat().st_size,
                "sha256": sha256_file(path),
            }
        )
    return records


def sql_path(path: str | Path) -> str:
    return Path(path).resolve().as_posix().replace("'", "''")
