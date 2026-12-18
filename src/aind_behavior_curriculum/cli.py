"""Command line interface, run with `python -m aind_behavior_curriculum`.

Examples:
    python -m aind_behavior_curriculum diagram depletion.json                    # -> ./depletion.svg
    python -m aind_behavior_curriculum diagram schema/*.json -o docs/curricula/  # one SVG per file
    python -m aind_behavior_curriculum diagram depletion.json -f svg,html,json -l vertical
    python -m aind_behavior_curriculum diagram my_pkg.curriculum:CURRICULUM      # a Curriculum (or a function returning one)
"""

import argparse
import glob
import importlib
import sys
from collections.abc import Sequence
from pathlib import Path

from aind_behavior_curriculum.curriculum import Curriculum
from aind_behavior_curriculum.diagram import FORMAT_BY_SUFFIX, FORMATS, CurriculumView, DiagramOptions, Format, render


def main(argv: Sequence[str] | None = None) -> int:
    """Entry point for `python -m aind_behavior_curriculum`."""
    parser = argparse.ArgumentParser(
        prog="python -m aind_behavior_curriculum", description="Tools for aind-behavior-curriculum."
    )
    commands = parser.add_subparsers(dest="command", required=True)

    diagram = commands.add_parser("diagram", help="Draw curriculum diagrams.")
    diagram.add_argument("inputs", nargs="+", help="Curriculum JSON files (globs allowed) or module:attribute.")
    diagram.add_argument("-o", "--output", default=".", help="Output file, or a folder (default: current folder).")
    diagram.add_argument("-f", "--format", help="Comma-separated formats: svg, html, json (default: svg).")
    diagram.add_argument("-l", "--layout", default="auto", choices=["auto", "vertical", "horizontal", "compact"])

    args = parser.parse_args(argv)
    try:
        for path in draw(args.inputs, Path(args.output), args.format, DiagramOptions(layout=args.layout)):
            print(path)
    except (ValueError, TypeError, OSError, ImportError, AttributeError) as e:
        print(f"{parser.prog}: error: {e}", file=sys.stderr)
        return 1
    return 0


def draw(inputs: Sequence[str], output: Path, formats: str | None, options: DiagramOptions) -> list[Path]:
    """Render every input in every format. Returns the files written.

    `output` is used as a file name when there is exactly one input and one format and it has
    a known suffix; otherwise it is a folder and files are named after their inputs.
    """
    sources = [s for pattern in inputs for s in (sorted(glob.glob(pattern)) if glob.has_magic(pattern) else [pattern])]
    if not sources:
        raise ValueError(f"No files match {' '.join(inputs)}.")

    from_suffix = FORMAT_BY_SUFFIX.get(output.suffix.lower())
    fmts: list[Format] = _parse_formats(formats) if formats else [from_suffix or "svg"]
    single_file = len(sources) == 1 and len(fmts) == 1 and from_suffix is not None

    written: list[Path] = []
    for source in sources:
        name, view = load(source)
        for fmt in fmts:
            target = output if single_file else output / f"{name}.{fmt}"
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(render(view, fmt, options), encoding="utf-8")
            written.append(target)
    return written


def load(source: str) -> tuple[str, CurriculumView]:
    """Load a curriculum from a JSON file or a `module:attribute` reference.

    The attribute can be a `Curriculum` or a function that returns one.
    """
    path = Path(source)
    if path.suffix.lower() == ".json" or path.exists():
        return path.stem, CurriculumView.from_json(path)

    module_name, _, attribute = source.partition(":")
    if not attribute:
        raise ValueError(f"'{source}' is neither a file nor a module:attribute reference.")
    obj = getattr(importlib.import_module(module_name), attribute)
    curriculum = obj if isinstance(obj, Curriculum) else obj()
    if not isinstance(curriculum, Curriculum):
        raise ValueError(f"'{source}' did not produce a Curriculum.")
    return attribute.lower(), CurriculumView.from_curriculum(curriculum)


def _parse_formats(text: str) -> list[Format]:
    """Parse `svg,html` into a list of formats, rejecting unknown ones."""
    formats: list[Format] = []
    for item in text.split(","):
        fmt = FORMAT_BY_SUFFIX.get("." + item.strip().lower())
        if fmt is None:
            raise ValueError(f"Unknown format '{item.strip()}'. Expected one of {', '.join(FORMATS)}.")
        formats.append(fmt)
    return formats
