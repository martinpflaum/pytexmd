"""Command-line interface for combining Sphinx builds into a static hub."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from .hub import generate_hub


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        description="Import existing Sphinx projects into a deployable documentation-style static website."
    )
    parser.add_argument(
        "inputs",
        nargs="+",
        help="Sphinx project roots, build/html directories, or folders containing multiple projects",
    )
    parser.add_argument("-o", "--output", required=True, help="Empty or previously generated website directory")
    parser.add_argument("--config", type=Path, help="JSON file with hub and per-project metadata")
    parser.add_argument("--title", help="Hub title; overrides the JSON configuration")
    parser.add_argument("--tagline", help="Hub tagline; overrides the JSON configuration")
    args = parser.parse_args(argv)

    config = {}
    config_dir = Path.cwd()
    if args.config is not None:
        config_path = args.config.expanduser().resolve()
        try:
            config = json.loads(config_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            parser.exit(1, f"pytexmd-hub: error: invalid configuration: {exc}\n")
        if not isinstance(config, dict):
            parser.exit(1, "pytexmd-hub: error: configuration must contain a JSON object\n")
        config_dir = config_path.parent
    if args.title is not None:
        config["title"] = args.title
    if args.tagline is not None:
        config["tagline"] = args.tagline

    try:
        index = generate_hub(args.inputs, args.output, config=config, config_dir=config_dir)
    except (OSError, ValueError, TypeError) as exc:
        parser.exit(1, f"pytexmd-hub: error: {exc}\n")
    print(f"Static website generated at: {index}")


if __name__ == "__main__":
    main()
