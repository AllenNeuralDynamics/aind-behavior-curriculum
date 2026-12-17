"""Render a `CurriculumView` as a self-contained SVG.

The SVG is a plain static image wherever scripts are disabled (e.g. `<img>` tags on GitHub).
Where scripts can run (opened directly, or placed inline in a page) stages and transitions
become clickable and the embedded curriculum can be downloaded.
"""

import json
from html import escape
from importlib import resources
from typing import Literal

from pydantic import BaseModel, Field

from aind_behavior_curriculum.diagram.layout import (
    Box,
    Direction,
    EdgeKind,
    Placement,
    arc_margin,
    classify,
    order,
    place,
    rank,
    route,
)
from aind_behavior_curriculum.diagram.view import CurriculumView, StageView, TransitionView, short_name

LayoutName = Literal["auto", "vertical", "horizontal", "compact"]

HEADER = 64
MARGIN = 24
CARD_W = 248
PAD = 14
LINE = 16
COMPACT = (180.0, 34.0)
PILL_H = 22
MAX_RULE_LABEL = 20  # longer rule names only appear in tooltips
LABEL_W = MAX_RULE_LABEL * 5.6  # room for a rule label beside an arc

# Rough average glyph widths, used to truncate text so it stays inside its box.
CHAR_W = {"name": 7.4, "line": 6.2, "pill": 6.0, "title": 9.0, "meta": 6.0}


class DiagramOptions(BaseModel):
    """How a curriculum diagram is drawn."""

    layout: LayoutName = Field(default="auto", description="`auto` picks vertical, or compact for large curricula.")
    compact_above: int = Field(default=8, description="`auto` switches to compact above this many stages.")
    interactive: bool = Field(default=True, description="Make stages clickable where the viewer allows scripts.")
    embed_curriculum: bool = Field(default=True, description="Embed the curriculum JSON so it can be downloaded.")


def asset(name: str) -> str:
    """Read a file shipped in the `assets` folder."""
    return resources.files("aind_behavior_curriculum.diagram").joinpath("assets", name).read_text(encoding="utf-8")


def resolve_layout(view: CurriculumView, layout: LayoutName, compact_above: int) -> tuple[Direction, bool]:
    """Turn a layout name into a direction and whether to draw compact nodes."""
    if layout == "auto":
        layout = "compact" if len(view.stages) > compact_above else "vertical"
    if layout == "compact":
        return "horizontal", True
    return layout, False


def render_svg(view: CurriculumView, options: DiagramOptions | None = None) -> str:
    """Render a curriculum diagram as an SVG document."""
    options = options or DiagramOptions()
    direction, compact = resolve_layout(view, options.layout, options.compact_above)
    graph, width, height = draw_stages(view, direction, compact)
    width = max(width, _text_width(_meta(view), "meta") + 2 * MARGIN, 280)
    height += HEADER

    embed = options.embed_curriculum
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" class="cv" width="{width:.0f}" height="{height:.0f}" '
        f'viewBox="0 0 {width:.0f} {height:.0f}" role="img" aria-label="{escape(view.name)} curriculum">',
        f"<style>{asset('diagram.css')}</style>",
        '<rect class="bg" width="100%" height="100%"/>',
        MARKERS,
        f'<text class="title" x="{MARGIN}" y="30">{escape(view.name)}</text>',
        f'<text class="meta" x="{MARGIN}" y="48">{escape(_meta(view))}</text>',
    ]
    if embed:
        parts.append(
            f'<text class="download" x="{width - MARGIN:.0f}" y="30" text-anchor="end">⬇ curriculum.json</text>'
        )
    parts.append(f'<g transform="translate(0 {HEADER})">{graph}</g>')
    if embed:
        parts.append(data_script(view))
    if embed and options.interactive:
        boot = "cvInit((document.currentScript && document.currentScript.closest('svg')) || document.documentElement);"
        parts.append(f"<script>{_cdata(asset('diagram.js') + boot)}</script>")
    parts.append("</svg>")
    return "".join(parts)


def data_script(view: CurriculumView) -> str:
    """The view and the serialized curriculum, embedded as JSON."""
    payload = json.dumps({"view": view.model_dump(mode="json"), "curriculum": view.source}, separators=(",", ":"))
    return f'<script type="application/json" class="cv-data">{_cdata(payload)}</script>'


def draw_stages(view: CurriculumView, direction: Direction, compact: bool) -> tuple[str, float, float]:
    """Draw the stage graph. Returns the SVG fragment and its size."""
    cards = {s.id: _compact_node(s) if compact else _card(s, view) for s in view.stages}
    sizes = {i: (w, h) for i, (w, h, _) in cards.items()}
    roots = [s.id for s in view.stages if s.is_start]
    gaps = (40.0, 18.0) if compact else (64.0, 28.0)
    placement, edges, badges = draw_graph(list(cards), sizes, view.transitions, roots, direction, gaps, True)

    nodes = []
    for stage in view.stages:
        box = placement.boxes[stage.id]
        state = " final" if stage.is_final else ""
        nodes.append(
            f'<g class="stage{state}" data-stage="{escape(stage.id)}" transform="translate({box.x:.1f} {box.y:.1f})">'
            f"<title>{escape(_stage_tooltip(stage))}</title>{cards[stage.id][2]}</g>"
        )
    return edges + "".join(nodes) + badges, placement.width, placement.height


def draw_graph(
    ids: list[str],
    sizes: dict[str, tuple[float, float]],
    transitions: list[TransitionView],
    roots: list[str],
    direction: Direction,
    gaps: tuple[float, float],
    clickable: bool,
) -> tuple[Placement, str, str]:
    """Lay out and draw the edges of a graph.

    `clickable` marks the stage graph: its edges get click targets and short rule labels.
    Returns the placement, the edges (drawn under the nodes) and the priority badges (drawn on top).
    """
    pairs = [(t.source, t.target) for t in transitions]
    layer, back = rank(ids, pairs, roots)
    kinds = classify(pairs, layer, back)
    loops = any(s == t for s, t in pairs)
    n_back = sum(k == "back" and s != t for k, (s, t) in zip(kinds, pairs, strict=True))
    n_skip = kinds.count("skip")

    loop_room = 30 if loops else 0
    if direction == "horizontal":
        label_room = 12 if clickable else 0  # rule names sit just above/below the arcs
        top = arc_margin(n_back) + loop_room + (label_room if n_back else 0)
        bottom = arc_margin(n_skip) + (label_room if n_skip else 0)
        margins = (MARGIN / 2 + top, MARGIN, MARGIN / 2 + bottom, MARGIN)
    else:
        label_room = LABEL_W if clickable else 0  # rule names sit beside the arcs
        left = arc_margin(n_back) + (label_room if n_back else 0)
        right = arc_margin(n_skip) + loop_room + (label_room if n_skip else 0)
        margins = (MARGIN / 2, MARGIN + right, MARGIN, MARGIN + left)
    placement = place(order(ids, pairs, layer), sizes, direction, gaps[0], gaps[1], margins)

    boxes = placement.boxes.values()
    x0, y0 = min(b.x for b in boxes), min(b.y for b in boxes)
    bounds = Box(x0, y0, max(b.x + b.w for b in boxes) - x0, max(b.y + b.h for b in boxes) - y0)

    edges, badges = [], []
    lanes = {"back": 0, "skip": 0, "forward": 0}
    for k, (t, kind) in enumerate(zip(transitions, kinds, strict=True)):
        if kind != "forward" and t.source != t.target:
            lanes[kind] += 1
        path, (mx, my) = route(
            placement.boxes[t.source], placement.boxes[t.target], kind, direction, lanes[kind] - 1, bounds
        )
        rank_cls = "1" if t.priority == 0 else "2"
        attrs = f' class="edge" data-edge="{k}"' if clickable else ' class="edge"'
        edges.append(
            f"<g{attrs}><title>{escape(_edge_tooltip(t))}</title>"
            f'<path class="e e{rank_cls}" d="{path}" marker-end="url(#cv-arrow{rank_cls})"/>'
            f'<path class="hit" d="{path}"/></g>'
        )
        badges.append(
            f'<circle class="badge{rank_cls}" cx="{mx:.1f}" cy="{my:.1f}" r="7.5"/>'
            f'<text class="badge-text" x="{mx:.1f}" y="{my + 3:.1f}" text-anchor="middle">{t.priority + 1}</text>'
        )
        label = short_name(t.rule)
        if clickable and len(label) <= MAX_RULE_LABEL:
            badges.append(_rule_label(label, mx, my, kind, direction))
    return placement, "".join(edges), "".join(badges)


def _rule_label(label: str, x: float, y: float, kind: EdgeKind, direction: Direction) -> str:
    """Place a rule name beside its badge, on the side facing away from the nodes."""
    if direction == "vertical" and kind == "back":
        return f'<text class="rule" x="{x - 11:.1f}" y="{y + 3.5:.1f}" text-anchor="end">{escape(label)}</text>'
    if direction == "horizontal":
        dy = 18 if kind == "skip" else -11
        return f'<text class="rule" x="{x:.1f}" y="{y + dy:.1f}" text-anchor="middle">{escape(label)}</text>'
    return f'<text class="rule" x="{x + 11:.1f}" y="{y + 3.5:.1f}">{escape(label)}</text>'


def _card(stage: StageView, view: CurriculumView) -> tuple[float, float, str]:
    """A stage card: name, task, policies and parameters. Returns (width, height, svg)."""
    inner = _policy_graph(stage)
    width = max(CARD_W, inner[0] + 2 * PAD if inner else 0)
    parts: list[str] = []
    y = PAD

    eyebrow = " · ".join(label for label, on in (("START", stage.is_start), ("FINAL", stage.is_final)) if on)
    if eyebrow:
        y += 9
        parts.append(f'<text class="eyebrow" x="{PAD}" y="{y}">{eyebrow}</text>')
        y += 4
    y += 14
    parts.append(f'<text class="name" x="{PAD}" y="{y}">{escape(_fit(stage.name, width - 2 * PAD, "name"))}</text>')
    y += 4

    for cls, text, full in _card_lines(stage, view, has_graph=inner is not None):
        y += LINE
        shown = _fit(text, width - 2 * PAD, "line")
        tooltip = f"<title>{escape(full)}</title>" if full and shown != text else ""
        parts.append(f'<text class="{cls}" x="{PAD}" y="{y}">{tooltip}{escape(shown)}</text>')

    if inner:
        y += 8
        parts.append(f'<g transform="translate({PAD} {y})">{inner[2]}</g>')
        y += inner[1]
    height = y + PAD
    background = [f'<rect class="card" width="{width}" height="{height}" rx="10"/>']
    if stage.is_start:
        background.append(f'<rect class="start-bar" x="0" y="10" width="3" height="{height - 20}"/>')
    return width, height, "".join(background + parts)


def _card_lines(stage: StageView, view: CurriculumView, has_graph: bool) -> list[tuple[str, str, str | None]]:
    """The text rows of a card, as (css class, text, full text shown as a tooltip if the row is truncated)."""
    lines: list[tuple[str, str, str | None]] = []
    if view.shared_task is None:
        version = f" v{stage.task_version}" if stage.task_version else ""
        lines.append(("line", f"{stage.task}{version}", None))

    if stage.policies and not has_graph:
        count = len(stage.policies)
        lines.append(("line", f"{count} {'policy' if count == 1 else 'policies'}", None))
        lines += [("line", ("▶ " if p.is_start else "  ") + short_name(p.rule), p.rule) for p in stage.policies]
    elif not stage.policies:
        lines.append(("faint", "no policies", None))

    if stage.parameters_preview is not None:
        lines += [("mono", f"{k} = {json.dumps(v)}", None) for k, v in stage.parameters_preview.items()]
    elif stage.parent is None:
        lines.append(("line", f"{stage.n_parameters} parameters", None))
    else:
        parent = view.stage(stage.parent).name
        if stage.n_changed:
            lines.append(("changed", f"Δ {stage.n_changed} parameters vs {parent}", None))
        else:
            lines.append(("faint", f"same parameters as {parent}", None))
    return lines


def _policy_graph(stage: StageView) -> tuple[float, float, str] | None:
    """A small graph of the stage's policies, drawn only when policies have transitions."""
    if not stage.policy_transitions:
        return None
    labels = {p.id: ("▶ " if p.is_start else "") + short_name(p.rule) for p in stage.policies}
    sizes = {i: (min(150.0, max(64.0, CHAR_W["pill"] * len(label) + 20)), float(PILL_H)) for i, label in labels.items()}
    roots = [p.id for p in stage.policies if p.is_start]
    placement, edges, badges = draw_graph(
        list(labels), sizes, stage.policy_transitions, roots, "horizontal", (44.0, 12.0), False
    )
    pills = []
    for p in stage.policies:
        box = placement.boxes[p.id]
        cls = "pill start" if p.is_start else "pill"
        text = _fit(labels[p.id], box.w - 14, "pill")
        pills.append(
            f"<g><title>{escape(p.rule)}</title>"
            f'<rect class="{cls}" x="{box.x:.1f}" y="{box.y:.1f}" width="{box.w:.1f}" height="{box.h}" rx="6"/>'
            f'<text class="pill-text" x="{box.x + 8:.1f}" y="{box.y + 15:.1f}">{escape(text)}</text></g>'
        )
    return placement.width, placement.height, edges + "".join(pills) + badges


def _compact_node(stage: StageView) -> tuple[float, float, str]:
    """A name-only pill for large curricula."""
    w, h = COMPACT
    rx = h / 2 if stage.is_final else 8
    parts = [
        f'<rect class="card" width="{w}" height="{h}" rx="{rx}"/>',
        f'<text class="pill-text" x="12" y="{h / 2 + 4}">{escape(_fit(stage.name, w - 40, "pill"))}</text>',
    ]
    if stage.is_start:
        parts.insert(1, f'<rect class="start-bar" x="0" y="8" width="3" height="{h - 16}"/>')
    if stage.policies:
        parts.append(
            f'<circle class="count" cx="{w - 14}" cy="{h / 2}" r="8"/>'
            f'<text class="count-text" x="{w - 14}" y="{h / 2 + 3}" text-anchor="middle">{len(stage.policies)}</text>'
        )
    return w, h, "".join(parts)


def _meta(view: CurriculumView) -> str:
    """The subtitle: version, counts and facts shared by every stage."""
    parts = [f"v{view.version}", f"{len(view.stages)} stages", f"{len(view.transitions)} transitions"]
    if view.shared_task:
        parts.append(f"task {view.shared_task}")
    if view.shared_metrics_provider:
        parts.append(f"metrics {short_name(view.shared_metrics_provider)}")
    return " · ".join(parts)


def _stage_tooltip(stage: StageView) -> str:
    """Hover text for a stage."""
    version = f" v{stage.task_version}" if stage.task_version else ""
    lines = [stage.name, f"{stage.task}{version}", f"{stage.n_parameters} parameters"]
    if stage.metrics_provider:
        lines.append(f"metrics: {stage.metrics_provider}")
    return "\n".join(lines)


def _edge_tooltip(t: TransitionView) -> str:
    """Hover text for a transition."""
    return f"priority {t.priority + 1} of {t.siblings}\n{t.rule}"


def _fit(text: str, available: float, style: str) -> str:
    """Truncate text with an ellipsis so it fits in `available` pixels."""
    limit = max(4, int(available / CHAR_W[style]))
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _text_width(text: str, style: str) -> float:
    """Approximate rendered width of a string."""
    return len(text) * CHAR_W[style]


def _cdata(text: str) -> str:
    """Wrap text in a CDATA section, splitting any `]]>` it contains."""
    return "<![CDATA[" + text.replace("]]>", "]]]]><![CDATA[>") + "]]>"


MARKERS = (
    "<defs>"
    '<marker id="cv-arrow1" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="7" markerHeight="7" orient="auto">'
    '<path d="M0 0L8 4L0 8z" fill="#2f6df6"/></marker>'
    '<marker id="cv-arrow2" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="7" markerHeight="7" orient="auto">'
    '<path d="M0 0L8 4L0 8z" fill="#9aa3b2"/></marker>'
    "</defs>"
)
