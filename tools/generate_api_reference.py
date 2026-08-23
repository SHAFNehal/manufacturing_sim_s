"""Generate plain-Markdown API documentation from public Python objects."""

from __future__ import annotations

import inspect
from pathlib import Path
from textwrap import dedent

import manufacturing_sim_s as api


ROOT = Path(__file__).resolve().parents[1]

CLASS_EXAMPLES = {
    "AGV": 'agv = AGV("AGV 1", position=(5, 5))',
    "Buffer": 'buffer = Buffer("WIP", position=(30, 10), width=8, depth=8, capacity=20)',
    "ConditionalRoute": 'decision = ConditionalRoute("grade", {"A": premium}, default=standard)',
    "Connection": 'connection = plant.connect(source, machine, worker=worker)',
    "Constant": "distribution = Constant(60)",
    "Distribution": "distribution = Constant(60)  # Concrete Distribution",
    "Exponential": "distribution = Exponential(mean=60)",
    "Forklift": 'forklift = Forklift("Forklift 1", position=(5, 5))',
    "Machine": 'machine = Machine("Cutting", (30, 10), 10, 8, processing_time=60)',
    "Normal": "distribution = Normal(mean=60, std=8)",
    "Part": 'part = result.parts[0]',
    "Plant": 'plant = Plant("Teaching Plant", width=100, height=60)',
    "ProbabilisticRoute": "decision = ProbabilisticRoute({machine_a: 0.5, machine_b: 0.5})",
    "Product": 'product = Product("A", [source, machine, sink])',
    "ReplicationResult": "replications = plant.run_replications(3, seed=42)",
    "ReworkRoute": "decision = ReworkRoute(machine, 0.1, sink, max_reworks=1)",
    "Route": "product = Product(\"A\", [Route(source, machine), Route(machine, sink)])",
    "ScenarioComparison": "comparison = compare(baseline, redesign)",
    "ScrapRoute": 'decision = ScrapRoute(0.05, sink, reason="inspection")',
    "SimulationResult": "result = plant.run(duration=3600, seed=42)",
    "Sink": 'sink = Sink("Shipping", (80, 20), 8, 8)',
    "Source": 'source = Source("Receiving", (5, 20), 8, 8, arrivals=60)',
    "Triangular": "distribution = Triangular(low=40, mode=60, high=90)",
    "Uniform": "distribution = Uniform(low=50, high=70)",
    "Worker": 'worker = Worker("Alex", position=(5, 5), skills="all")',
}

VARIABLE_NAMES = {
    "Plant": "plant",
    "SimulationResult": "result",
    "ReplicationResult": "replications",
    "ScenarioComparison": "comparison",
    "Part": "part",
    "Worker": "worker",
    "Machine": "machine",
    "Distribution": "distribution",
    "Constant": "distribution",
    "Uniform": "distribution",
    "Normal": "distribution",
    "Exponential": "distribution",
    "Triangular": "distribution",
    "ConditionalRoute": "decision",
    "ProbabilisticRoute": "decision",
    "ReworkRoute": "decision",
    "ScrapRoute": "decision",
}


def signature(obj: object) -> str:
    try:
        return str(inspect.signature(obj))
    except (TypeError, ValueError):
        return ""


def documentation(obj: object) -> str:
    text = inspect.getdoc(obj) or "No public description is available."
    return dedent(text).strip()


def example(name: str, member_name: str | None = None, *, property_: bool = False) -> str:
    """Return a short beginner-facing example for every documented API item."""
    if member_name is None:
        if name.endswith("Error") or name == "ManufacturingSimError":
            return f'try:\n    plant.validate()\nexcept {name} as error:\n    print(error)'
        if name == "compare":
            return "comparison = compare(baseline, redesign)"
        return CLASS_EXAMPLES.get(name, f"value = {name}(...)")
    variable = VARIABLE_NAMES.get(name, name[:1].lower() + name[1:])
    if property_:
        return f"value = {variable}.{member_name}"
    special = {
        ("Plant", "add"): "plant.add(source, machine, sink, product)",
        ("Plant", "connect"): "plant.connect(source, machine, worker=worker)",
        ("Plant", "connection"): "connection = plant.connection(source, machine)",
        ("Plant", "distance"): "feet = plant.distance(source, machine)",
        ("Plant", "move"): "plant.move(machine, position=(40, 20))",
        ("Plant", "run"): "result = plant.run(duration=3600, seed=42)",
        ("Plant", "run_replications"): "replications = plant.run_replications(10, seed=42)",
        ("Plant", "load_config"): 'plant = Plant.load_config("outputs/configs/layout.json")',
        ("Plant", "save_config"): 'plant.save_config("outputs/configs/layout.json")',
        ("SimulationResult", "part_history"): 'history = result.part_history("Part-000001")',
        ("SimulationResult", "snapshot"): "result.snapshot(at=7200)",
        ("SimulationResult", "export_csv"): 'result.export_csv("outputs/csv")',
        ("SimulationResult", "export_instructor_results"): 'result.export_instructor_results("expected.json")',
        ("ScenarioComparison", "export_csv"): 'comparison.export_csv("outputs/csv/comparison.csv")',
        ("ReplicationResult", "export_csv"): 'replications.export_csv("outputs/csv/replications.csv")',
        ("Distribution", "sample"): "seconds = distribution.sample(rng)",
        ("Machine", "time_for"): 'distribution = machine.time_for("Product A")',
        ("Worker", "has_skill"): 'can_transport = worker.has_skill("transport")',
        ("ConditionalRoute", "choose"): "destination = decision.choose(part, rng)",
        ("ProbabilisticRoute", "choose"): "destination = decision.choose(part, rng)",
        ("ReworkRoute", "choose"): "destination = decision.choose(part, rng)",
        ("ScrapRoute", "choose"): "destination = decision.choose(part, rng)",
        ("Part", "record"): 'part.record(120, "inspection", resource="Inspection")',
    }
    return special.get((name, member_name), f"value = {variable}.{member_name}()")


def example_block(code: str) -> list[str]:
    return ["**Example**", "", f"```python\n{code}\n```", ""]


def main() -> None:
    lines = [
        "# API Reference",
        "",
        "All names below are importable directly from `manufacturing_sim_s`. "
        "Times are seconds, distances are feet, and speeds are feet per second.",
        "",
    ]
    for name in api.__all__:
        obj = getattr(api, name)
        if inspect.isclass(obj):
            lines.extend(
                [
                    f"## `{name}`",
                    "",
                    f"```python\n{name}{signature(obj)}\n```",
                    "",
                    documentation(obj),
                    "",
                    *example_block(example(name)),
                ]
            )
            members = []
            for member_name, member in inspect.getmembers(obj):
                if member_name.startswith("_"):
                    continue
                if isinstance(member, property) or inspect.isfunction(member) or inspect.ismethod(member):
                    module = getattr(member, "__module__", obj.__module__)
                    if not str(module).startswith("manufacturing_sim_s"):
                        continue
                    members.append((member_name, member))
            for member_name, member in members:
                member_object = member.fget if isinstance(member, property) else member
                kind = "property" if isinstance(member, property) else "method"
                shown_signature = "" if kind == "property" else signature(member_object)
                lines.extend(
                    [
                        f"### `{name}.{member_name}{shown_signature}`",
                        "",
                        f"*{kind.capitalize()}.* {documentation(member_object)}",
                        "",
                        *example_block(
                            example(name, member_name, property_=isinstance(member, property))
                        ),
                    ]
                )
        elif inspect.isfunction(obj):
            lines.extend(
                [
                    f"## `{name}{signature(obj)}`",
                    "",
                    documentation(obj),
                    "",
                    *example_block(example(name)),
                ]
            )
    (ROOT / "docs" / "api-reference.md").write_text("\n".join(lines), encoding="utf-8")


if __name__ == "__main__":
    main()
