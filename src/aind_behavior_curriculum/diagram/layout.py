"""Layered graph layout in pure Python.

Nodes are assigned to layers (longest path from the roots), ordered within each layer
to reduce crossings, and placed along a main axis. Edges that point back to an earlier
layer, or skip over a layer, are routed around the nodes as arcs.
"""

from dataclasses import dataclass
from typing import Literal

Direction = Literal["vertical", "horizontal"]
EdgeKind = Literal["forward", "back", "skip"]

LANE_GAP = 14
ARC_GAP = 22


@dataclass
class Box:
    """A placed node."""

    x: float
    y: float
    w: float
    h: float

    @property
    def cx(self) -> float:
        """Horizontal center."""
        return self.x + self.w / 2

    @property
    def cy(self) -> float:
        """Vertical center."""
        return self.y + self.h / 2


@dataclass
class Placement:
    """Result of placing a layered graph."""

    boxes: dict[str, Box]
    width: float
    height: float


def rank(ids: list[str], edges: list[tuple[str, str]], roots: list[str]) -> tuple[dict[str, int], set[int]]:
    """Assign each node a layer and find the edges that point backwards.

    Args:
        ids: Node ids, in their natural order.
        edges: (source, target) pairs.
        roots: Nodes to start the depth-first search from (others follow in `ids` order).

    Returns:
        A mapping of node id to layer index, and the indices of back edges.
    """
    out: dict[str, list[int]] = {i: [] for i in ids}
    for k, (s, _) in enumerate(edges):
        out[s].append(k)

    back: set[int] = set()
    state: dict[str, str] = {}

    def visit(node: str) -> None:
        """Depth-first search; an edge to a node still being visited closes a cycle."""
        state[node] = "open"
        for k in out[node]:
            target = edges[k][1]
            if state.get(target) == "open":
                back.add(k)
            elif target not in state:
                visit(target)
        state[node] = "done"

    for node in [*roots, *ids]:
        if node not in state:
            visit(node)

    layer = {i: 0 for i in ids}
    forward = [e for k, e in enumerate(edges) if k not in back]
    for _ in ids:  # longest path; the forward edges form a DAG so this settles in len(ids) passes
        changed = False
        for s, t in forward:
            if layer[t] < layer[s] + 1:
                layer[t] = layer[s] + 1
                changed = True
        if not changed:
            break
    return layer, back


def classify(edges: list[tuple[str, str]], layer: dict[str, int], back: set[int]) -> list[EdgeKind]:
    """Label each edge as forward (next layer), skip (jumps layers) or back."""
    kinds: list[EdgeKind] = []
    for k, (s, t) in enumerate(edges):
        if k in back:
            kinds.append("back")
        elif layer[t] - layer[s] > 1:
            kinds.append("skip")
        else:
            kinds.append("forward")
    return kinds


def order(ids: list[str], edges: list[tuple[str, str]], layer: dict[str, int]) -> list[list[str]]:
    """Group nodes by layer and order each layer by the average position of its parents."""
    layers: list[list[str]] = [[] for _ in range(max(layer.values(), default=0) + 1)]
    for i in ids:
        layers[layer[i]].append(i)

    parents: dict[str, list[str]] = {i: [] for i in ids}
    for s, t in edges:
        if layer[s] < layer[t]:
            parents[t].append(s)

    for _ in range(2):
        pos = {node: k for members in layers for k, node in enumerate(members)}
        for members in layers[1:]:
            members.sort(key=lambda n: sum(pos[p] for p in parents[n]) / len(parents[n]) if parents[n] else pos[n])
    return layers


def place(
    layers: list[list[str]],
    sizes: dict[str, tuple[float, float]],
    direction: Direction,
    layer_gap: float,
    node_gap: float,
    margins: tuple[float, float, float, float],
) -> Placement:
    """Place ordered layers of nodes.

    Layers run left to right (horizontal) or top to bottom (vertical). Nodes within a
    layer are stacked across the other axis and centered.

    Args:
        layers: Ordered node ids per layer.
        sizes: (width, height) of every node.
        direction: Main axis.
        layer_gap: Space between consecutive layers.
        node_gap: Space between nodes of the same layer.
        margins: Space kept free on the (top, right, bottom, left).
    """
    top, right, bottom, left = margins
    horizontal = direction == "horizontal"

    def main(n: str) -> float:
        """Size of a node along the layers."""
        return sizes[n][0] if horizontal else sizes[n][1]

    def cross(n: str) -> float:
        """Size of a node across the layers."""
        return sizes[n][1] if horizontal else sizes[n][0]

    spans = [sum(cross(n) for n in members) + node_gap * (len(members) - 1) for members in layers]
    widest = max(spans, default=0)

    boxes: dict[str, Box] = {}
    at_main = left if horizontal else top
    for members, span in zip(layers, spans, strict=True):
        thickness = max((main(n) for n in members), default=0)
        at_cross = (top if horizontal else left) + (widest - span) / 2
        for n in members:
            w, h = sizes[n]
            offset = (thickness - main(n)) / 2
            if horizontal:
                boxes[n] = Box(at_main + offset, at_cross, w, h)
            else:
                boxes[n] = Box(at_cross, at_main + offset, w, h)
            at_cross += cross(n) + node_gap
        at_main += thickness + layer_gap
    at_main -= layer_gap

    if horizontal:
        return Placement(boxes, at_main + right, top + widest + bottom)
    return Placement(boxes, left + widest + right, at_main + bottom)


def arc_margin(lanes: int) -> float:
    """Room needed beside the graph for `lanes` nested arcs."""
    return ARC_GAP + LANE_GAP * lanes + 6 if lanes else 0


def route(
    src: Box, dst: Box, kind: EdgeKind, direction: Direction, lane: int, bounds: Box
) -> tuple[str, tuple[float, float]]:
    """Draw an edge as a cubic Bézier.

    Forward edges connect facing sides. Back edges arc above (horizontal) or to the left
    (vertical) of the graph; skip edges arc below or to the right. Each arc gets its own lane.

    Returns:
        The SVG path data and the curve's midpoint (where the priority badge goes).
    """
    if src is dst:
        return _self_loop(src, direction)

    horizontal = direction == "horizontal"
    reach = ARC_GAP + LANE_GAP * lane
    if kind == "forward":
        if horizontal:
            p0, p3 = (src.x + src.w, src.cy), (dst.x, dst.cy)
            mid = (p0[0] + p3[0]) / 2
            p1, p2 = (mid, p0[1]), (mid, p3[1])
        else:
            p0, p3 = (src.cx, src.y + src.h), (dst.cx, dst.y)
            mid = (p0[1] + p3[1]) / 2
            p1, p2 = (p0[0], mid), (p3[0], mid)
    elif horizontal:
        if kind == "back":
            p0, p3 = (src.cx - 14, src.y), (dst.cx + 14, dst.y)
            level = bounds.y - reach
        else:
            p0, p3 = (src.cx + 14, src.y + src.h), (dst.cx - 14, dst.y + dst.h)
            level = bounds.y + bounds.h + reach
        p1, p2 = (p0[0], _toward(p0[1], level)), (p3[0], _toward(p3[1], level))
    else:
        if kind == "back":
            p0, p3 = (src.x, src.cy), (dst.x, dst.cy)
            level = bounds.x - reach
        else:
            p0, p3 = (src.x + src.w, src.cy), (dst.x + dst.w, dst.cy)
            level = bounds.x + bounds.w + reach
        p1, p2 = (_toward(p0[0], level), p0[1]), (_toward(p3[0], level), p3[1])

    path = f"M{p0[0]:.1f} {p0[1]:.1f} C{p1[0]:.1f} {p1[1]:.1f},{p2[0]:.1f} {p2[1]:.1f},{p3[0]:.1f} {p3[1]:.1f}"
    midpoint = (
        (p0[0] + 3 * p1[0] + 3 * p2[0] + p3[0]) / 8,
        (p0[1] + 3 * p1[1] + 3 * p2[1] + p3[1]) / 8,
    )
    return path, midpoint


def _toward(start: float, level: float) -> float:
    """Control point that makes a symmetric Bézier arc peak exactly at `level`."""
    return start + (level - start) * 4 / 3


def _self_loop(box: Box, direction: Direction) -> tuple[str, tuple[float, float]]:
    """A small loop on the node's outer corner."""
    if direction == "horizontal":
        x, y = box.x + box.w - 22, box.y
        path = f"M{x:.1f} {y:.1f} C{x:.1f} {y - 30:.1f},{x + 40:.1f} {y - 30:.1f},{x + 22:.1f} {y + 2:.1f}"
        return path, (x + 16, y - 22)
    x, y = box.x + box.w, box.y + 10
    path = f"M{x:.1f} {y:.1f} C{x + 30:.1f} {y:.1f},{x + 30:.1f} {y + 34:.1f},{x + 2:.1f} {y + 22:.1f}"
    return path, (x + 22, y + 15)
