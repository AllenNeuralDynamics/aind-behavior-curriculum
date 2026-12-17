"""Render a `CurriculumView` as a single-file HTML explorer.

The page shows the diagram (vertical, horizontal or compact) next to a side panel with
each stage's details: policies, parameter changes from the previous stage, a parameter
tree and the raw JSON. Everything is inlined, so the file works offline and without a server.
"""

import json
from html import escape

from aind_behavior_curriculum.diagram.svg import DiagramOptions, LayoutName, asset, render_svg, resolve_layout
from aind_behavior_curriculum.diagram.view import CurriculumView

VIEWS: tuple[tuple[LayoutName, str], ...] = (
    ("vertical", "Vertical"),
    ("horizontal", "Horizontal"),
    ("compact", "Compact"),
)


def render_html(view: CurriculumView, options: DiagramOptions | None = None) -> str:
    """Render the curriculum explorer as an HTML document."""
    options = options or DiagramOptions()
    direction, compact = resolve_layout(view, options.layout, options.compact_above)
    first = "compact" if compact else direction

    buttons, panes = [], []
    for name, label in VIEWS:
        svg = render_svg(view, DiagramOptions(layout=name, interactive=False, embed_curriculum=False))
        on = name == first
        buttons.append(f'<button data-view="{name}" class="{"on" if on else ""}">{label}</button>')
        panes.append(f'<div class="view" data-view="{name}"{"" if on else " hidden"}>{svg}</div>')

    payload = json.dumps({"view": view.model_dump(mode="json"), "curriculum": view.source}, separators=(",", ":"))
    payload = payload.replace("</", "<\\/")  # keep the JSON from closing its <script> tag
    title = escape(view.name)
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title} · curriculum</title>
<style>{asset("diagram.css")}{asset("explorer.css")}</style>
</head>
<body>
<header>
  <h1>{title}</h1><span class="meta">v{escape(view.version)}</span><span class="spacer"></span>
  {"".join(buttons)}
  <button class="download-all" data-act="download-all">⬇ {title}.json</button>
</header>
<main>
  <div class="canvas">{"".join(panes)}</div>
  <aside id="panel"></aside>
</main>
<script type="application/json" id="cv-data">{payload}</script>
<script>{asset("diagram.js")}{asset("explorer.js")}</script>
</body>
</html>
"""
