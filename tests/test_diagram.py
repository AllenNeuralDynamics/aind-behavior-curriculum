"""Curriculum diagram tests: view, layout, renderers, export_diagram and the CLI."""

import json
import re
from pathlib import Path
from xml.etree import ElementTree

import example_project as ex
import example_project_2 as ex2
import pytest

from aind_behavior_curriculum.cli import main
from aind_behavior_curriculum.curriculum_utils import export_diagram
from aind_behavior_curriculum.diagram import CurriculumView, DiagramOptions, render, render_html, render_svg
from aind_behavior_curriculum.diagram.layout import Box, classify, order, place, rank, route
from aind_behavior_curriculum.diagram.view import count_changes, flatten


def serialized(stages: list[tuple[str, dict]], edges: dict[int, list[int]]) -> dict:
    """A minimal serialized curriculum, like the JSON files written by `export_json`."""
    nodes = {
        str(i): {
            "name": name,
            "task": {"name": "Task", "version": "1.0", "task_parameters": params},
            "graph": {"nodes": {}, "graph": {}},
            "start_policies": [],
            "metrics_provider": "pkg.metrics.provider",
        }
        for i, (name, params) in enumerate(stages)
    }
    graph = {str(s): [[f"pkg.rules.r{s}_{t}", t] for t in targets] for s, targets in edges.items()}
    return {"name": "Synthetic", "version": "0.1.0", "graph": {"nodes": nodes, "graph": graph}}


# a -> b -> c -> d, with a regression c -> b and a skip b -> d
LOOPY = serialized(
    [("a", {"x": 1}), ("b", {"x": 2, "y": [1, 2]}), ("c", {"x": 2, "y": [1, 2]}), ("d", {"x": 3, "y": []})],
    {0: [1], 1: [2, 3], 2: [3, 1]},
)


def all_example_curricula():
    """Every curriculum shipped with the examples."""
    return [
        ex.construct_curriculum(),
        ex2.construct_track_curriculum(),
        ex2.construct_tree_curriculum(),
        ex2.construct_policy_triangle_curriculum(),
        ex2.construct_stage_triangle_curriculum(),
    ]


# ---- view -------------------------------------------------------------------------------


def test_flatten_and_count_changes():
    assert flatten({"a": {"b": [1, {"c": None}]}, "e": {}}) == {"a.b[0]": 1, "a.b[1].c": None}
    assert count_changes({"x": 1, "y": None}, {"x": 2, "z": 0}) == 3  # changed, removed, added


def test_view_from_dict_classifies_transitions():
    view = CurriculumView.from_dict(LOOPY)
    kinds = {(t.source, t.target): t.kind for t in view.transitions}
    assert kinds == {
        ("0", "1"): "forward",
        ("1", "2"): "forward",
        ("1", "3"): "skip",
        ("2", "3"): "forward",
        ("2", "1"): "back",
    }
    assert [s.layer for s in view.stages] == [0, 1, 2, 3]
    assert [s.is_start for s in view.stages] == [True, False, False, False]
    assert [s.is_final for s in view.stages] == [False, False, False, True]


def test_view_parameter_summary():
    view = CurriculumView.from_dict(LOOPY)
    a, b, c, d = view.stages
    assert (a.parent, a.n_changed) == (None, None)
    assert (b.parent, b.n_changed) == ("0", 3)  # x changed, y[0] and y[1] added
    assert (c.parent, c.n_changed) == ("1", 0)  # the regression c -> b is not used as parent
    assert d.parent == "2"  # closest earlier stage (c), not the skip from b
    assert view.shared_task == "Task v1.0"
    assert view.shared_metrics_provider == "pkg.metrics.provider"
    assert a.parameters_preview == {"x": 1}


def test_view_from_curriculum_matches_from_json(tmp_path: Path):
    curriculum = ex.construct_curriculum()
    path = tmp_path / "c.json"
    path.write_text(curriculum.model_dump_json(), encoding="utf-8")
    assert CurriculumView.from_curriculum(curriculum) == CurriculumView.from_json(path)


def test_view_reads_policies():
    view = CurriculumView.from_curriculum(ex.construct_curriculum())
    stage_a = next(s for s in view.stages if s.name == "StageA")
    assert len(stage_a.policies) == 3
    assert [p.is_start for p in stage_a.policies].count(True) == 1
    assert {t.priority for t in stage_a.policy_transitions} == {0, 1}
    graduated = next(s for s in view.stages if s.name == "GRADUATED")
    assert graduated.is_final and not graduated.policies


# ---- layout -----------------------------------------------------------------------------


def test_rank_handles_cycles_and_self_loops():
    edges = [("a", "b"), ("b", "c"), ("c", "a"), ("b", "b")]
    layer, back = rank(["a", "b", "c"], edges, ["a"])
    assert layer == {"a": 0, "b": 1, "c": 2}
    assert classify(edges, layer, back) == ["forward", "forward", "back", "back"]


def test_place_does_not_overlap_nodes():
    ids = ["a", "b", "c", "d"]
    edges = [("a", "b"), ("a", "c"), ("b", "d"), ("c", "d")]
    layer, _ = rank(ids, edges, ["a"])
    sizes = {i: (100.0, 40.0) for i in ids}
    for direction in ("horizontal", "vertical"):
        placement = place(order(ids, edges, layer), sizes, direction, 50, 20, (10, 10, 10, 10))
        boxes = list(placement.boxes.values())
        for i, p in enumerate(boxes):
            assert p.x >= 10 and p.y >= 10 and p.x + p.w <= placement.width and p.y + p.h <= placement.height
            for q in boxes[i + 1 :]:
                assert p.x + p.w <= q.x or q.x + q.w <= p.x or p.y + p.h <= q.y or q.y + q.h <= p.y


def test_route_arcs_stay_outside_the_graph():
    bounds = Box(0, 0, 300, 100)
    src, dst = Box(200, 0, 100, 100), Box(0, 0, 100, 100)
    _, (_, y) = route(src, dst, "back", "horizontal", 0, bounds)
    assert y < 0  # above the nodes
    _, (_, y) = route(dst, src, "skip", "horizontal", 0, bounds)
    assert y > 100  # below the nodes
    path, _ = route(src, src, "back", "vertical", 0, bounds)
    assert path.startswith("M")


# ---- renderers --------------------------------------------------------------------------


def embedded(svg: str) -> dict:
    """The JSON embedded in an SVG, read the way a browser would (CDATA sections joined)."""
    root = ElementTree.fromstring(svg)
    data = next(e for e in root.iter("{http://www.w3.org/2000/svg}script") if e.get("class") == "cv-data")
    return json.loads(data.text or "")


@pytest.mark.parametrize("layout", ["auto", "vertical", "horizontal", "compact"])
def test_render_svg_for_every_example(layout):
    for curriculum in all_example_curricula():
        view = CurriculumView.from_curriculum(curriculum)
        svg = render_svg(view, DiagramOptions(layout=layout))
        assert svg.startswith("<svg") and svg.endswith("</svg>")
        assert svg.count('class="stage') == len(view.stages)
        assert svg.count('data-edge="') == len(view.transitions)
        assert embedded(svg)["curriculum"] == curriculum.model_dump(mode="json")
        assert "cvInit(" in svg


def test_render_svg_without_embedding():
    svg = render_svg(CurriculumView.from_dict(LOOPY), DiagramOptions(embed_curriculum=False))
    assert "cv-data" not in svg and "cvInit(" not in svg and "curriculum.json" not in svg


def test_render_svg_escapes_text():
    data = serialized([("<b>&</b>", {}), ("]]>", {})], {0: [1]})
    svg = render_svg(CurriculumView.from_dict(data))
    assert "<b>" not in svg.split("<script")[0]
    assert embedded(svg)["curriculum"]["graph"]["nodes"]["1"]["name"] == "]]>"


def test_auto_layout_switches_to_compact():
    stages = [(f"s{i}", {}) for i in range(10)]
    view = CurriculumView.from_dict(serialized(stages, {i: [i + 1] for i in range(9)}))
    assert 'rx="17.0"' not in render_svg(view, DiagramOptions(compact_above=20))  # cards
    assert 'height="34.0"' in render_svg(view, DiagramOptions(compact_above=8))  # pills


def test_render_html():
    view = CurriculumView.from_dict(LOOPY)
    html = render_html(view)
    assert html.startswith("<!doctype html>")
    assert html.count("<svg") == 3  # vertical, horizontal, compact
    assert 'id="cv-data"' in html and "function cvInit" in html
    assert render(view, "html") == html


def test_render_json_and_unknown_format():
    view = CurriculumView.from_dict(LOOPY)
    assert CurriculumView.model_validate_json(render(view, "json")).model_dump() == view.model_dump()
    with pytest.raises(ValueError):
        render(view, "png")  # type: ignore[arg-type]


# ---- export_diagram ---------------------------------------------------------------------


def test_export_diagram_formats(tmp_path: Path):
    curriculum = ex.construct_curriculum()
    assert export_diagram(curriculum).startswith("<svg")
    export_diagram(curriculum, tmp_path / "plain")
    assert (tmp_path / "plain.svg").read_text(encoding="utf-8").startswith("<svg")
    export_diagram(curriculum, tmp_path / "c.html", layout="horizontal")
    assert (tmp_path / "c.html").read_text(encoding="utf-8").startswith("<!doctype html>")
    export_diagram(curriculum, tmp_path / "c.json")
    assert json.loads((tmp_path / "c.json").read_text(encoding="utf-8"))["name"] == curriculum.name
    with pytest.raises(ValueError):
        export_diagram(curriculum, tmp_path / "c.png")


def test_export_diagram_from_json_file(tmp_path: Path):
    source = tmp_path / "loopy.json"
    source.write_text(json.dumps(LOOPY), encoding="utf-8")
    assert "Synthetic" in export_diagram(source)


# ---- CLI --------------------------------------------------------------------------------


def test_cli_single_file(tmp_path: Path, capsys):
    source = tmp_path / "loopy.json"
    source.write_text(json.dumps(LOOPY), encoding="utf-8")
    assert main(["diagram", str(source), "-o", str(tmp_path / "out.svg")]) == 0
    assert (tmp_path / "out.svg").exists()
    assert "out.svg" in capsys.readouterr().out


def test_cli_glob_into_folder(tmp_path: Path):
    for name in ("one", "two"):
        (tmp_path / f"{name}.json").write_text(json.dumps(LOOPY), encoding="utf-8")
    out = tmp_path / "out"
    assert main(["diagram", str(tmp_path / "*.json"), "-o", str(out), "-f", "svg,html,json", "-l", "horizontal"]) == 0
    assert sorted(p.name for p in out.iterdir()) == [
        "one.html", "one.json", "one.svg", "two.html", "two.json", "two.svg",
    ]  # fmt: skip


def test_cli_module_reference(tmp_path: Path):
    assert main(["diagram", "example_project.curriculum:construct_curriculum", "-o", str(tmp_path)]) == 0
    assert (tmp_path / "construct_curriculum.svg").exists()


def test_cli_errors(tmp_path: Path, capsys):
    assert main(["diagram", str(tmp_path / "*.json")]) == 1
    assert main(["diagram", "not_a_reference"]) == 1
    assert main(["diagram", "example_project.curriculum:construct_curriculum", "-f", "png"]) == 1
    assert main(["diagram", "json:dumps", "-o", str(tmp_path)]) == 1  # not a Curriculum
    assert "error" in capsys.readouterr().err


# ---- stage cards: one line per policy ---------------------------------------------------

LONG_POLICIES = [f"pkg.policies.learn_to_run_{i}" for i in range(4)]


def with_policies(rules: list[str]) -> dict:
    """A synthetic curriculum whose first stage has these policies (the first one a start policy)."""
    data = serialized([("a", {"x": 1}), ("b", {"x": 2})], {0: [1]})
    stage = data["graph"]["nodes"]["0"]
    stage["graph"] = {"nodes": {str(i): rule for i, rule in enumerate(rules)}, "graph": {}}
    stage["start_policies"] = rules[:1]
    return data


def test_card_lists_every_policy_on_its_own_line():
    long_names = [r.rsplit(".", 1)[-1] for r in LONG_POLICIES]
    svg = render_svg(CurriculumView.from_dict(with_policies(LONG_POLICIES)))
    texts = ["".join(e.itertext()) for e in ElementTree.fromstring(svg).iter("{http://www.w3.org/2000/svg}text")]
    for name in long_names:
        assert any(name in t for t in texts), name
    assert "▶ " + long_names[0] in texts
    assert "4 policies" in texts


def test_card_grows_with_policy_count():
    def card_height(n: int) -> float:
        view = CurriculumView.from_dict(with_policies([f"p.r{i}" for i in range(n)]))
        svg = ElementTree.fromstring(render_svg(view))
        return max(
            float(r.get("height")) for r in svg.iter("{http://www.w3.org/2000/svg}rect") if "card" in r.get("class", "")
        )

    assert card_height(5) > card_height(1)


def test_overlong_policy_name_is_truncated_with_full_name_tooltip():
    rule = "pkg.policies." + "x" * 80
    svg = render_svg(CurriculumView.from_dict(with_policies([rule])))
    assert "…" in svg
    assert re.search(rf"<text[^>]*><title>{re.escape(rule)}</title>[^<]*…", svg)
