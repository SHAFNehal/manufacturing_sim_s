"""Generate plain-Markdown API documentation from public Python objects."""

from __future__ import annotations

import inspect
from pathlib import Path
from textwrap import dedent

import manufacturing_sim_s as api


ROOT = Path(__file__).resolve().parents[1]

CLASS_EXAMPLES = {
    "MachineCycle": "tasks = MachineCycle(load_time=2, unload_time=1, unattended=True)",
    "CNC": 'profile = CNC(cuts="drill:8,finish:6", tool_life=100)',
    "Lathe": "profile = Lathe(revolutions=300, rpm=600)",
    "Mill": "profile = Mill(path_length=2, feed=6)",
    "Press": "profile = Press(strokes=3, strokes_per_minute=60, die_change=45)",
    "InjectionMolder": "profile = InjectionMolder(cavities=3, cooling_time=8)",
    "Furnace": "profile = Furnace(batch_min=2, batch_max=6, heating_time=60)",
    "RobotCell": 'profile = RobotCell(robot="Arm", pick_time=1, place_time=2)',
    "Welder": "profile = Welder(seam_length=2, weld_speed=4)",
    "Gauge": "profile = Gauge(nominal=20, tolerance=.05, drift=.01)",
    "Packer": "profile = Packer(pack_size=4)",
    "Palletizer": "profile = Palletizer(rows=2, columns=3, layers=4)",
    "Printer3D": "profile = Printer3D(tray_size=4, material_per_part=2, deposition_rate=6)",
    "ManualStation": "profile = ManualStation(learning=.1, fatigue_per_hour=.04)",
    "AMR": 'amr = AMR("Outbound", (5, 5), speed=5)',
    "ASRS": 'rack = ASRS("Rack", (20, 10), 8, 8, capacity=12)',
    "Chute": 'slide = Chute("Slide", (20, 10), 12, 4)',
    "ElectricPalletTruck": 'truck = ElectricPalletTruck("Truck", (5, 5))',
    "GravityRoller": 'rollers = GravityRoller("Rollers", (20, 10), 12, 4, capacity=4)',
    "HandCart": 'cart = HandCart("Cart", (5, 5), capacity=3)',
    "OverheadCrane": 'crane = OverheadCrane("Bridge", (5, 5), operator=Worker("Sam", (3, 3)))',
    "PalletJack": 'jack = PalletJack("Jack", (5, 5))',
    "RailGuidedVehicle": 'rail = RailGuidedVehicle("Rail", (5, 5), axis="y")',
    "RobotArm": 'arm = RobotArm("Arm", (5, 5), reach=12)',
    "TuggerTrain": 'train = TuggerTrain("Train", (5, 5), capacity=4)',
    "VerticalLift": 'lift = VerticalLift("Lift", (20, 10), 6, 6, length=15)',
    "ProductionPlan": 'plan = ProductionPlan.from_csv("factory_data")',
    "ProductionOrder": 'order = ProductionOrder("Rush", "Kit", 20, due=3600, priority=2)',
    "Arrival": 'batch = Arrival(0, "Tube", 20)',
    "ArrivalSchedule": 'schedule = ArrivalSchedule([Arrival(0, "Tube", 20)], repeat=600)',
    "RateSchedule": 'schedule = RateSchedule([RateWindow(0, 7200, 45, "Tube")])',
    "RateWindow": 'window = RateWindow(0, 7200, 45, "Tube")',
    "Calendar": 'window = Calendar("Receiving", 300, 3600)',
    "Trigger": 'trigger = Trigger("machine", "Press", "Tray", max_events=8)',
    "StockItem": 'item = StockItem("Bearing", "Stores", initial=20)',
    "Receipt": 'delivery = Receipt(600, "Bearing", 12)',
    "Supplier": 'vendor = Supplier("Foundry", reliability=0.9, delay=600)',
    "Transfer": 'move = Transfer(10, "Bearing", "Stores", "Line", 2)',
    "StockAction": 'check = StockAction(60, "count", "Bearing", "Stores", 8)',
    "InventoryPolicy": 'policy = InventoryPolicy(dispatch="ready", rejected_kit="return")',
    "Inventory": 'stock = Inventory([StockItem("Bearing", "Stores", 20)])',
    "BillOfMaterials": 'bom = BillOfMaterials({"Kit": {"Bearing": 2}})',
    "Operations": 'rules = Operations(batches={"Oven": Batch(2, 4)}, chargers=2)',
    "Order": 'order = Order("Rush", "Plate", quantity=4, due=120, priority=5)',
    "Stock": 'stock = Stock(initial=6, reorder_point=1, safety_stock=1, lot=6, lead_time=45)',
    "Batch": 'batch = Batch(minimum=2, maximum=4)',
    "Inspection": 'inspection = Inspection(defect=0.06, detection=0.95)',
    "Maintenance": 'service = Maintenance(interval=120, duration=18)',
    "Costs": 'costs = Costs(price=18, purchase=12000)',
    "Target": 'target = Target("units_produced", ">=", 14, points=6)',
    "export_comparison": 'export_comparison([rep_a, rep_b], "outputs/animations/designs.html")',
    "AGV": 'agv = AGV("AGV 1", position=(5, 5), speed=6.0)',
    "Buffer": 'buffer = Buffer("WIP", position=(30, 10), width=8, depth=8, capacity=20)',
    "ChoiceParam": 'param = ChoiceParam("AGV Fleet.dispatch_rule", ["nearest_idle", "round_robin"])',
    "Combiner": 'combiner = Combiner("Assembly", position=(50, 10), width=10, depth=8, processing_time=90, batch_size=2)',
    "ConditionalRoute": 'decision = ConditionalRoute("grade", {"A": premium}, default=standard)',
    "Connection": 'connection = plant.connect(source, machine, worker=worker)',
    "Constant": "distribution = Constant(60)",
    "Conveyor": 'conveyor = Conveyor("Belt 1", position=(20, 10), width=12, depth=4, speed=2.0, capacity=6)',
    "Distribution": "distribution = Constant(60)  # Concrete Distribution",
    "DynamicRoute": 'decision = DynamicRoute([machine_a, machine_b], policy=my_policy)',
    "Experiment": 'exp = Experiment(plant, {"Cutting.capacity": [1, 2]}, replications=3, duration=3600, seed=42)',
    "ExperimentResult": "exp_result = exp.run()",
    "Exponential": "distribution = Exponential(mean=60)",
    "FailureProfile": 'failures = FailureProfile(mtbf=Exponential(1800), mttr=Uniform(120, 240), mode="busy_time")',
    "FloatParam": 'param = FloatParam("AGV 1.speed", low=3.0, high=10.0)',
    "Forklift": 'forklift = Forklift("Forklift 1", position=(5, 5))',
    "IntParam": 'param = IntParam("Cutting.capacity", low=1, high=4)',
    "KanbanLoop": 'kanban = KanbanLoop(upstream=mach_a, downstream=mach_b, cards=4)',
    "Machine": 'machine = Machine("Cutting", (30, 10), 10, 8, processing_time=60)',
    "NavGraph": "nav = NavGraph(plant)",
    "Normal": "distribution = Normal(mean=60, std=8)",
    "ObservationBuilder": 'obs_builder = ObservationBuilder(plant, mode="vector")',
    "OptimizationResult": "opt_result = optimizer.run()",
    "Optimizer": 'optimizer = Optimizer(plant, [IntParam("Cutting.capacity", 1, 3)], objective="throughput_scheduled")',
    "Part": "part = result.parts[0]",
    "Plant": 'plant = Plant("Teaching Plant", width=100, height=60)',
    "PlantEnv": 'env = PlantEnv(plant, duration=3600, mode="event", obs_mode="vector", record_traces=True)',
    "Policy": "class MyPolicy:\n    def select_action(self, obs, valid_actions, context):\n        return valid_actions[0]",
    "ProbabilisticRoute": "decision = ProbabilisticRoute({machine_a: 0.5, machine_b: 0.5})",
    "Product": 'product = Product("A", [source, machine, sink])',
    "ReplicationResult": "replications = plant.run_replications(3, seed=42)",
    "ResourcePool": 'pool = ResourcePool("AGV Fleet", [agv1, agv2], dispatch_rule="nearest_idle")',
    "RewardFunction": "reward_fn = RewardFunction(throughput_weight=10.0, wip_weight=0.01)",
    "ReworkRoute": "decision = ReworkRoute(machine, 0.1, sink, max_reworks=1)",
    "Route": 'product = Product("A", [Route(source, machine), Route(machine, sink)])',
    "ScenarioComparison": "comparison = compare(baseline, redesign)",
    "ScrapRoute": 'decision = ScrapRoute(0.05, sink, reason="inspection")',
    "Separator": 'separator = Separator("Unpack", position=(60, 10), width=8, depth=8, processing_time=30, split_count=2)',
    "ShiftSchedule": "shifts = ShiftSchedule([(0, 14_400), (16_200, 28_800)])",
    "SimulationEngine": "engine = SimulationEngine(plant, duration=3600, seed=42)",
    "SimulationResult": "result = plant.run(duration=3600, seed=42)",
    "Sink": 'sink = Sink("Shipping", (80, 20), 8, 8)',
    "Source": 'source = Source("Receiving", (5, 20), 8, 8, arrivals=60)',
    "Triangular": "distribution = Triangular(low=40, mode=60, high=90)",
    "Uniform": "distribution = Uniform(low=50, high=70)",
    "Worker": 'worker = Worker("Alex", position=(5, 5), skills="all")',
}

VARIABLE_NAMES = {
    "ProductionPlan": "plan",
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
    notes = {
        "ProductionPlan": "Configure orders, stock, source schedules, calendars and events together.",
        "ProductionOrder": "Request a finished product. Larger priorities release first among eligible orders.",
        "Arrival": "Demand for a named product at an absolute time in seconds.",
        "ArrivalSchedule": "Timed batches in input order. Zero repeat runs the table once.",
        "RateWindow": "Poisson batch intensity per hour between start and end.",
        "Calendar": "Source admission window from start inclusive to end exclusive.",
        "Trigger": "Generate bounded demand after a machine completion, inventory threshold crossing or order fulfillment.",
        "StockItem": "One account per SKU and location. The first location supplies production. A positive lot size enables replenishment.",
        "Receipt": "Add a dated external delivery to a stock account.",
        "Supplier": "Set on-time probability, late delay and the fraction supplied per automatic purchase.",
        "Transfer": "Move free stock between connected storage locations using the assigned transport.",
        "StockAction": "Schedule a count, quarantine, clear, discard or order cancellation.",
        "InventoryPolicy": "Choose ready or fifo dispatch and how to handle rejected kit siblings.",
        "Operations": "Plant-wide fleet constraints and named production rules. Traffic reservations and AGV charging default to enabled.",
        "Order": "Request a product quantity with absolute release and due times in seconds. Larger priorities release first.",
        "Stock": "Source inventory replenishment. The trigger is reorder point plus safety stock.",
        "Batch": "Minimum and maximum same-product units per machine cycle. A short final group stays unfinished.",
        "Inspection": "Per-visit defect probability and conditional detection probability. Detected units go to scrap.",
        "Maintenance": "Service a machine slot before its next cycle once the interval has elapsed.",
        "Target": "One grading criterion. Use <=, >= or ==. A failed required criterion cancels the total score.",
        "Operations.from_dict": "Construct operations and nested rules from a JSON-compatible mapping.",
        "Operations.validate": "Check policy parameters and plant references. Plant validation calls this automatically.",
        "SimulationResult.order_metrics": "Order fulfillment, outstanding units, on-time count and total late seconds per order.",
        "SimulationResult.inventory": "Time-ordered stock events by source, including stockouts and receipts.",
        "SimulationResult.assess": "Evaluate weighted targets and required constraints. Returns the score and evidence for each target.",
        "SimulationResult.economics": "Return costs, profit, annual ROI and payback using the supplied Costs or classroom defaults.",
        "SimulationResult.little_law": "Check time-weighted WIP against clipped entity residence over the observation window.",
        "SimulationResult.oee": "Return availability, performance, quality and OEE by machine. Map machine names to ideal seconds per cycle.",
        "SimulationResult.value_stream": "Return recorded processing, waiting and transport steps by part. Requires recorded traces.",
        "SimulationResult.export_report": "Write a printable HTML report. Optional keywords are costs, ideal_cycles, targets and analyst. With the ai extra installed, pass a saved profile name or an Assistant as analyst to send metrics for interpretation.",
        "ScenarioComparison.export_html": "Write a synchronized comparison of the selected scenarios and metrics.",
    }
    text = notes.get(getattr(obj, "__qualname__", "")) or inspect.getdoc(obj) or "No public description is available."
    return dedent(text).strip()


def example(name: str, member_name: str | None = None, *, property_: bool = False) -> str:
    """Return a short beginner-facing example for every documented API item."""
    if member_name is None:
        if name.endswith("Error") or name == "ManufacturingSimError":
            return f'try:\n    plant.validate()\nexcept {name} as error:\n    print(error)'
        if name == "compare":
            return "comparison = compare(baseline, redesign)"
        if name == "compare_replications":
            return "comparison = compare_replications(rep_a, rep_b)"
        if name == "export_html_viewer":
            return 'export_html_viewer(result, "outputs/animations/run.html")'
        if name == "view_result":
            return "view_result(result)"
        if name == "apply_parameter_spec":
            return 'apply_parameter_spec(plant, "Cutting.capacity", 2)'
        return CLASS_EXAMPLES.get(name, f"value = {name}(...)")
    variable = VARIABLE_NAMES.get(name, name[:1].lower() + name[1:])
    if property_:
        return f"value = {variable}.{member_name}"
    if member_name == "travel_seconds":
        return f"seconds = {variable}.travel_seconds(20, loaded=True)"
    if member_name == "validate_stop":
        return f"{variable}.validate_stop({variable}.center)"
    if member_name == "path" and name != "Plant":
        return f"points, feet = {variable}.path(plant, (2, 2), (6, 2), lambda path: False)"
    special = {
        ("ProductionPlan", "from_csv"): 'plan = ProductionPlan.from_csv("factory_data")',
        ("ProductionPlan", "from_records"): 'plan = ProductionPlan.from_records({"orders": []})',
        ("ProductionPlan", "to_csv"): 'plan.to_csv("factory_data")',
        ("ProductionPlan", "inject"): 'plan.inject(120, "Tube", 3)',
        ("ProductionPlan", "validate"): 'plan.validate(plant)',
        ("ProductionPlan", "check_project_limits"): 'plan.check_project_limits(3600)',
        ("Operations", "from_dict"): 'rules = Operations.from_dict({"chargers": 2})',
        ("Operations", "validate"): "rules.validate(plant)",
        ("SimulationResult", "assess"): "score = result.assess([target], costs)",
        ("SimulationResult", "economics"): "budget = result.economics(costs)",
        ("SimulationResult", "oee"): 'equipment = result.oee({"Oven": 24})',
        ("SimulationResult", "export_report"): 'result.export_report("outputs/report.html", targets=[target], costs=costs)',
        ("SimulationResult", "export_html"): 'result.export_html("outputs/animations/run.html")',
        ("ScenarioComparison", "export_html"): 'comparison.export_html("outputs/animations/comparison.html")',
        ("PlantEnv", "render_html"): 'env.render_html("outputs/animations/rollout.html")',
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
        "For the optional `manufacturing_sim_s.ai` package, see [AI projects in Python](ai-projects.md), "
        "[draft fields](plant-drafts.md#draft-format) and [extension rules](addons.md).",
        "",
        "See [production machines](machines.md) for equipment profiles and rates per minute.",
        "",
        "See [production planning](production-planning.md) for release schedules, inventory and assemblies.",
        "",
        "See the [operations study](operations-study.md) for complete examples, fleet defaults, cost assumptions and assessment formulas.",
        "",
        "All names below are importable directly from `manufacturing_sim_s`. "
        "Times are seconds, distances are feet, and speeds are feet per second.",
        "",
    ]
    for name in api.__all__:
        obj = getattr(api, name)
        if inspect.isclass(obj) or inspect.isfunction(obj):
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
        if inspect.isclass(obj):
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
    (ROOT / "docs" / "api-reference.md").write_text("\n".join(lines), encoding="utf-8")


if __name__ == "__main__":
    main()
