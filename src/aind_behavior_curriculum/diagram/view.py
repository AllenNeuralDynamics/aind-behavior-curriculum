"""A layout-independent description of a curriculum, built from its serialized form.

Working from the serialized dictionary (rather than live objects) means a curriculum JSON
file can be drawn without installing the package that defined its rules and tasks.
"""

import json
import os
from pathlib import Path
from typing import Any

from pydantic import BaseModel, PrivateAttr

from aind_behavior_curriculum.curriculum import Curriculum
from aind_behavior_curriculum.diagram.layout import EdgeKind, classify, rank

PREVIEW_LIMIT = 3  # stages with this many parameters or fewer list them in full


def short_name(reference: str) -> str:
    """Last component of a fully qualified reference, e.g. `pkg.rules.t1` -> `t1`."""
    return reference.rsplit(".", 1)[-1]


def flatten(value: Any, prefix: str = "") -> dict[str, Any]:
    """Flatten nested parameters to `{"a.b[0].c": leaf}`. Empty containers produce no entries."""
    if isinstance(value, dict):
        items = [(f"{prefix}.{k}" if prefix else str(k), v) for k, v in value.items()]
    elif isinstance(value, list):
        items = [(f"{prefix}[{i}]", v) for i, v in enumerate(value)]
    else:
        return {prefix: value}
    flat: dict[str, Any] = {}
    for key, child in items:
        flat.update(flatten(child, key))
    return flat


def count_changes(before: dict[str, Any], after: dict[str, Any]) -> int:
    """Number of flattened parameters that differ, including added or removed ones."""
    missing = object()
    return sum(before.get(k, missing) != after.get(k, missing) for k in before.keys() | after.keys())


class TransitionView(BaseModel):
    """A transition between two stages, or between two policies of a stage."""

    source: str
    target: str
    rule: str
    priority: int
    """0 is evaluated first."""
    siblings: int
    """Number of transitions leaving `source`."""
    kind: EdgeKind = "forward"


class PolicyView(BaseModel):
    """A policy inside a stage."""

    id: str
    rule: str
    is_start: bool


class StageView(BaseModel):
    """A stage, summarized for drawing."""

    id: str
    name: str
    task: str
    task_version: str | None
    metrics_provider: str | None
    policies: list[PolicyView]
    policy_transitions: list[TransitionView]
    n_parameters: int
    parameters_preview: dict[str, Any] | None
    """All parameters, when there are few enough to show."""
    parent: str | None
    """Stage that parameter changes are counted against: the closest earlier stage leading here."""
    n_changed: int | None
    layer: int
    is_start: bool
    is_final: bool


class CurriculumView(BaseModel):
    """Everything needed to draw a curriculum, independent of layout or output format."""

    name: str
    version: str
    stages: list[StageView]
    transitions: list[TransitionView]
    shared_task: str | None
    """Task name and version, when every stage uses the same one."""
    shared_metrics_provider: str | None

    _source: dict[str, Any] = PrivateAttr(default_factory=dict)

    @property
    def source(self) -> dict[str, Any]:
        """The serialized curriculum this view was built from."""
        return self._source

    def stage(self, stage_id: str) -> StageView:
        """Look up a stage by id."""
        return next(s for s in self.stages if s.id == stage_id)

    @classmethod
    def from_curriculum(cls, curriculum: Curriculum) -> "CurriculumView":
        """Build a view from a curriculum object."""
        return cls.from_dict(curriculum.model_dump(mode="json"))

    @classmethod
    def from_json(cls, path: str | os.PathLike[str]) -> "CurriculumView":
        """Build a view from a curriculum JSON file."""
        return cls.from_dict(json.loads(Path(path).read_text(encoding="utf-8")))

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "CurriculumView":
        """Build a view from a serialized curriculum (the output of `Curriculum.model_dump`)."""
        nodes: dict[str, Any] = data["graph"]["nodes"]
        ids = list(nodes)
        transitions = _transitions(data["graph"].get("graph", {}))

        incoming = {t.target for t in transitions}
        starts = [i for i in ids if i not in incoming] or ids[:1]
        layer, back = rank(ids, [(t.source, t.target) for t in transitions], starts)
        for t, kind in zip(
            transitions, classify([(t.source, t.target) for t in transitions], layer, back), strict=True
        ):
            t.kind = kind

        # Changes are counted against the closest earlier stage leading here.
        parent: dict[str, str] = {}
        for t in sorted(transitions, key=lambda t: -layer[t.source]):
            if t.kind != "back":
                parent.setdefault(t.target, t.source)

        params = {i: flatten(nodes[i]["task"].get("task_parameters", {})) for i in ids}
        stages = [
            _stage(
                i, nodes[i], params, parent.get(i), layer[i], i in starts, not any(t.source == i for t in transitions)
            )
            for i in ids
        ]

        tasks = {_task_label(s) for s in stages}
        providers = {s.metrics_provider for s in stages}
        view = cls(
            name=data.get("name", "Curriculum"),
            version=str(data.get("version", "")),
            stages=stages,
            transitions=transitions,
            shared_task=tasks.pop() if len(tasks) == 1 else None,
            shared_metrics_provider=providers.pop() if len(providers) == 1 else None,
        )
        view._source = data
        return view


def _task_label(stage: StageView) -> str:
    """Task name and version, e.g. `AindVrForaging v0.6.7`."""
    return f"{stage.task} v{stage.task_version}" if stage.task_version else stage.task


def _transitions(graph: dict[str, list[list[Any]]]) -> list[TransitionView]:
    """Read a serialized `{source: [[rule, target], ...]}` adjacency list."""
    return [
        TransitionView(source=str(s), target=str(t), rule=str(rule), priority=p, siblings=len(edges))
        for s, edges in graph.items()
        for p, (rule, t) in enumerate(edges)
    ]


def _stage(
    stage_id: str,
    node: dict[str, Any],
    params: dict[str, dict[str, Any]],
    parent: str | None,
    layer: int,
    is_start: bool,
    is_final: bool,
) -> StageView:
    """Summarize one serialized stage."""
    task = node["task"]
    policy_graph = node.get("graph") or {}
    policy_nodes: dict[str, str] = policy_graph.get("nodes", {})
    start_policies = set(node.get("start_policies") or [])
    policy_transitions = _transitions(policy_graph.get("graph", {}))

    if policy_transitions:
        ids = list(policy_nodes)
        roots = [i for i in ids if policy_nodes[i] in start_policies]
        edges = [(t.source, t.target) for t in policy_transitions]
        p_layer, p_back = rank(ids, edges, roots)
        for t, kind in zip(policy_transitions, classify(edges, p_layer, p_back), strict=True):
            t.kind = kind

    own = params[stage_id]
    return StageView(
        id=stage_id,
        name=node["name"],
        task=task["name"],
        task_version=task.get("version"),
        metrics_provider=node.get("metrics_provider"),
        policies=[PolicyView(id=k, rule=v, is_start=v in start_policies) for k, v in policy_nodes.items()],
        policy_transitions=policy_transitions,
        n_parameters=len(own),
        parameters_preview=own if len(own) <= PREVIEW_LIMIT else None,
        parent=parent,
        n_changed=count_changes(params[parent], own) if parent is not None else None,
        layer=layer,
        is_start=is_start,
        is_final=is_final,
    )
