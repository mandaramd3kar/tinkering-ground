from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Any

from .builder import build_graph
from .exporter import export_demo
from .generator import generate
from .modeling import train_models
from .validation import validate_all


def _project_root() -> Path:
    return Path.cwd().resolve()


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="fraud-graph", description="Synthetic graph fraud playground"
    )
    subcommands = parser.add_subparsers(dest="command", required=True)

    generate_parser = subcommands.add_parser("generate", help="Generate synthetic Parquet data")
    generate_parser.add_argument("--profile", required=True)
    generate_parser.add_argument("--seed", type=int)
    generate_parser.add_argument("--output", default="data/generated")
    generate_parser.add_argument("--transactions", type=int)
    generate_parser.add_argument("--chunk-size", type=int, default=250_000)
    generate_parser.add_argument("--workers", type=int, default=4)
    generate_parser.add_argument("--overwrite", action="store_true")

    graph_parser = subcommands.add_parser(
        "build-graph", help="Build temporal features and graph projections"
    )
    graph_parser.add_argument("--data", default="data/generated")
    graph_parser.add_argument("--output", default="artifacts/full/features")
    graph_parser.add_argument("--workers", type=int, default=4)

    train_parser = subcommands.add_parser("train", help="Train row and graph models")
    train_parser.add_argument("--features", default="artifacts/full/features")
    train_parser.add_argument("--output", default="artifacts/full/models")
    train_parser.add_argument("--seed", type=int, default=20260910)

    export_parser = subcommands.add_parser("export-demo", help="Export bounded browser artifacts")
    export_parser.add_argument("--data", default="data/generated")
    export_parser.add_argument("--features", default="artifacts/full/features")
    export_parser.add_argument("--models", default="artifacts/full/models")
    export_parser.add_argument("--output", default="web/public/data")
    export_parser.add_argument("--cases", type=int, default=12)
    export_parser.add_argument("--max-nodes", type=int, default=300)
    export_parser.add_argument("--max-edges", type=int, default=1_000)

    validate_parser = subcommands.add_parser(
        "validate", help="Validate profile, data, and demo artifacts"
    )
    validate_parser.add_argument("--profile", default="profiles/marketplace-5m.yaml")
    validate_parser.add_argument("--data", default="data/generated")
    validate_parser.add_argument("--artifacts", default="web/public/data")
    validate_parser.add_argument(
        "--scope", choices=["profile", "data", "demo", "all"], default="all"
    )
    return parser


def _resolve(root: Path, value: str) -> Path:
    path = Path(value)
    return path.resolve() if path.is_absolute() else (root / path).resolve()


def run(arguments: list[str] | None = None) -> dict[str, Any]:
    args = _parser().parse_args(arguments)
    root = _project_root()
    if args.command == "generate":
        return generate(
            _resolve(root, args.profile),
            _resolve(root, args.output),
            project_root=root,
            seed=args.seed,
            transactions=args.transactions,
            chunk_size=args.chunk_size,
            workers=args.workers,
            overwrite=args.overwrite,
        )
    if args.command == "build-graph":
        return build_graph(
            _resolve(root, args.data),
            _resolve(root, args.output),
            project_root=root,
            workers=args.workers,
        )
    if args.command == "train":
        return train_models(
            _resolve(root, args.features),
            _resolve(root, args.output),
            project_root=root,
            seed=args.seed,
        )
    if args.command == "export-demo":
        return export_demo(
            _resolve(root, args.data),
            _resolve(root, args.features),
            _resolve(root, args.models),
            _resolve(root, args.output),
            project_root=root,
            schemas_path=root / "schemas",
            cases=args.cases,
            max_nodes=min(args.max_nodes, 500),
            max_edges=min(args.max_edges, 2_000),
        )
    if args.command == "validate":
        return validate_all(
            profile_path=_resolve(root, args.profile),
            data_path=_resolve(root, args.data),
            artifacts_path=_resolve(root, args.artifacts),
            schemas_path=root / "schemas",
            scope=args.scope,
        )
    raise AssertionError(f"Unhandled command: {args.command}")


def main(arguments: list[str] | None = None) -> int:
    started = time.perf_counter()
    command = arguments[0] if arguments else (sys.argv[1] if len(sys.argv) > 1 else None)
    try:
        result = run(arguments)
        print(
            json.dumps(
                {
                    "status": "success",
                    "command": command,
                    "duration_seconds": round(time.perf_counter() - started, 3),
                    "result": result,
                    "warnings": [],
                },
                default=str,
            )
        )
        return 0
    except (ValueError, FileNotFoundError, FileExistsError) as error:
        print(
            json.dumps(
                {
                    "status": "error",
                    "command": command,
                    "duration_seconds": round(time.perf_counter() - started, 3),
                    "error": str(error),
                }
            ),
            file=sys.stderr,
        )
        return 5
    except Exception as error:  # noqa: BLE001  # pragma: no cover - final CLI boundary
        print(
            json.dumps(
                {
                    "status": "error",
                    "command": command,
                    "duration_seconds": round(time.perf_counter() - started, 3),
                    "error": f"{type(error).__name__}: {error}",
                }
            ),
            file=sys.stderr,
        )
        return 10


if __name__ == "__main__":
    raise SystemExit(main())
