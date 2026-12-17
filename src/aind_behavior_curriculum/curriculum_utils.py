"""
Useful Placeholders when making Curriculums
"""

import os
from pathlib import Path
from typing import Any, Literal

from pydantic import Field

from aind_behavior_curriculum.curriculum import Curriculum, Stage
from aind_behavior_curriculum.diagram import FORMAT_BY_SUFFIX, CurriculumView, DiagramOptions, Format, render
from aind_behavior_curriculum.task import Task, TaskParameters


class Graduated(Task):
    """
    Utility Final Task.
    """

    name: Literal["Graduated"] = "Graduated"  # pyright: ignore[reportIncompatibleVariableOverride]
    task_parameters: TaskParameters = Field(default=TaskParameters(), description="Fill w/ Parameter Defaults")


GRADUATED = Stage(name="GRADUATED", task=Graduated())


def export_diagram(
    curriculum: Curriculum | str | os.PathLike[str],
    path: str | os.PathLike[str] | None = None,
    **options: Any,
) -> str:
    """Draw a curriculum as an SVG image, an HTML explorer, or a JSON description.

    Args:
        curriculum: A curriculum, or the path to a serialized curriculum JSON file.
        path: Optional file to write. The format follows its suffix (`.svg`, `.html` or `.json`);
            a path without a suffix gets `.svg`. If omitted, an SVG is returned and nothing is written.
        **options: Drawing options, see `aind_behavior_curriculum.diagram.DiagramOptions`
            (e.g. `layout="horizontal"`).

    Returns:
        The rendered document.
    """
    fmt: Format | None = "svg"
    if path is not None:
        path = Path(path)
        if not path.suffix:
            path = path.with_suffix(".svg")
        fmt = FORMAT_BY_SUFFIX.get(path.suffix.lower())
        if fmt is None:
            raise ValueError(f"Unsupported diagram format '{path.suffix}'. Use .svg, .html or .json.")

    if isinstance(curriculum, Curriculum):
        curriculum.validate_curriculum()
        view = CurriculumView.from_curriculum(curriculum)
    else:
        view = CurriculumView.from_json(curriculum)

    output = render(view, fmt, DiagramOptions(**options))
    if path is not None:
        Path(path).write_text(output, encoding="utf-8")
    return output


def export_json(curriculum: Curriculum, path: str | os.PathLike[str]) -> None:
    """
    Export curriculum json to export path
    """

    path = Path(path)
    if not path.suffix == ".json":
        raise ValueError("Please add .json extension to end of json_path.")

    curriculum.validate_curriculum()

    with open(path, "w", encoding="utf-8") as f:
        print(path)
        f.write(curriculum.model_dump_json(indent=3))
