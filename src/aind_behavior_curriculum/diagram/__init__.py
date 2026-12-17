"""Curriculum diagrams: static SVG, a single-file HTML explorer, and a JSON description.

Example:
    ```python
    from aind_behavior_curriculum.diagram import CurriculumView, render

    view = CurriculumView.from_json("schema/depletion.json")
    svg = render(view, "svg")
    ```
"""

from typing import Literal

from aind_behavior_curriculum.diagram.html import render_html
from aind_behavior_curriculum.diagram.svg import DiagramOptions, render_svg
from aind_behavior_curriculum.diagram.view import CurriculumView, PolicyView, StageView, TransitionView

Format = Literal["svg", "html", "json"]
FORMATS: tuple[Format, ...] = ("svg", "html", "json")
FORMAT_BY_SUFFIX: dict[str, Format] = {f".{fmt}": fmt for fmt in FORMATS}


def render(view: CurriculumView, fmt: Format = "svg", options: DiagramOptions | None = None) -> str:
    """Render a curriculum view in one of the supported formats.

    Args:
        view: The curriculum to draw.
        fmt: `svg` (static image), `html` (interactive explorer) or `json` (the view itself,
            for other tools such as dashboards to draw).
        options: Drawing options. Ignored for `json`.
    """
    if fmt == "svg":
        return render_svg(view, options)
    if fmt == "html":
        return render_html(view, options)
    if fmt == "json":
        return view.model_dump_json(indent=2)
    raise ValueError(f"Unknown format {fmt!r}. Expected one of {', '.join(FORMATS)}.")


__all__ = [
    "FORMATS",
    "FORMAT_BY_SUFFIX",
    "CurriculumView",
    "DiagramOptions",
    "Format",
    "PolicyView",
    "StageView",
    "TransitionView",
    "render",
    "render_html",
    "render_svg",
]
