"""Generate paired, output-cleared course notebooks and expected-result templates."""

from __future__ import annotations

import json
from pathlib import Path

import nbformat as nbf


ROOT = Path(__file__).resolve().parents[1]

INSTALL = r'''# Clean-runtime installation and output setup
import importlib.util
import subprocess
import sys
from pathlib import Path

project_root = next(
    (candidate for candidate in [Path.cwd(), *Path.cwd().parents]
     if (candidate / "pyproject.toml").exists()),
    None,
)
if importlib.util.find_spec("manufacturing_sim_s") is None:
    if project_root is not None:
        subprocess.check_call([sys.executable, "-m", "pip", "install", "-e", str(project_root)])
    else:
        subprocess.check_call([
            sys.executable, "-m", "pip", "install",
            "git+https://github.com/SHAFNehal/manufacturing_sim_s.git",
        ])

output_root = (project_root or Path.cwd()) / "outputs"
for folder in ("plots", "animations", "csv", "configs"):
    (output_root / folder).mkdir(parents=True, exist_ok=True)
print("Outputs:", output_root)'''

IMPORTS = '''import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from manufacturing_sim_s import (
    AGV, Buffer, Constant, Exponential, Forklift, Machine, Normal,
    Plant, ProbabilisticRoute, Product, Sink, Source, Worker, compare,
)
SEED = 4380'''

ANALYZE = '''display(result.headline_metrics)
display(result.machine_metrics)
display(result.worker_metrics)
display(result.transporter_metrics)
display(result.buffer_metrics)
display(result.source_metrics)
display(result.product_metrics)
display(result.part_metrics.head())
display(result.from_to_matrix)
plot_stem = "".join(c if c.isalnum() or c in "-_" else "_" for c in result.scenario_name)
result.plot_wip(path=output_root / "plots" / f"{plot_stem}_wip.png")
result.plot_queue_lengths(path=output_root / "plots" / f"{plot_stem}_queues.png")
result.plot_cumulative_production(path=output_root / "plots" / f"{plot_stem}_production.png")
result.plot_utilization(path=output_root / "plots" / f"{plot_stem}_utilization.png")
result.plot_lead_times(path=output_root / "plots" / f"{plot_stem}_lead_time.png")
result.plot_machine_states(path=output_root / "plots" / f"{plot_stem}_machine_states.png")
result.plot_travel(path=output_root / "plots" / f"{plot_stem}_travel.png")
result.spaghetti_diagram(path=output_root / "plots" / f"{plot_stem}_spaghetti.png")
result.worker_spaghetti_diagram(path=output_root / "plots" / f"{plot_stem}_worker_paths.png")
plt.show()'''

ANIMATE = '''# Notebook-native playback; GIF and MP4 are saved automatically.
result.animate(frames=6, fps=3, output_dir=output_root / "animations")'''

EXPORT = '''csv_files = result.export_csv(output_root / "csv")
print("Exported", len(csv_files), "CSV tables")'''

LAB1 = r'''# Python foundations
course = "ETDD 4380"
scheduled_seconds = 600
processing_options = [35, 45, 55]
settings = {"arrival_time": 40, "processing_time": processing_options[1]}

def seconds_to_minutes(seconds):
    return seconds / 60

for value in processing_options:
    if value <= settings["processing_time"]:
        print(value, "seconds =", seconds_to_minutes(value), "minutes")

# NumPy, Pandas, and Matplotlib basics
sample = np.array(processing_options)
display(pd.DataFrame({"processing_seconds": sample, "minutes": sample / 60}))
plt.plot(sample, marker="o"); plt.ylabel("Seconds"); plt.xlabel("Option"); plt.show()

# First manufacturing model: Source -> Machine -> Sink
plant = Plant("Lab 1 First Model", 75, 35)
worker = Worker("Worker 1", (2, 2), skills="all")
source = Source("Raw Material", (3, 14), 6, 6, arrivals=Constant(settings["arrival_time"]))
machine = Machine("Machine 1", (28, 13), 8, 8,
                  processing_time=settings["processing_time"], worker=worker)
sink = Sink("Shipping", (58, 14), 6, 6)
product = Product("Practice Part", [source, machine, sink])
plant.add(worker, source, machine, sink, product)
plant.connect(source, machine, worker=worker)
plant.connect(machine, sink, worker=worker)
print(plant.validate())
plant.visualize(); plt.show()
result = plant.run(duration=scheduled_seconds, seed=SEED)'''

LAB2 = r'''def build_lab2(name, split_roles):
    plant = Plant(name, 80, 35)
    source = Source("Raw Material", (3, 14), 6, 6, arrivals=35)
    machine = Machine("Machine", (31, 13), 9, 8, processing_time=55,
                      required_skill="machining")
    sink = Sink("Output", (64, 14), 6, 6)
    if split_roles:
        transporter = Worker("Transporter", (2, 2), skills=["transport"])
        operator = Worker("Operator", (5, 2), skills=["machining"])
    else:
        transporter = operator = Worker(
            "Combined Worker", (2, 2), skills=["transport", "machining"]
        )
    machine.worker = operator
    product = Product("Part", [source, machine, sink])
    plant.add(source, machine, sink, transporter, operator, product)
    plant.connect(source, machine, worker=transporter)
    plant.connect(machine, sink, worker=transporter)
    return plant

scenario_a = build_lab2("Lab 2 - One Worker", False)
scenario_b = build_lab2("Lab 2 - Separate Roles", True)
print(scenario_a.validate())
scenario_a.visualize(); plt.show()
baseline = scenario_a.run(duration=900, seed=SEED)
redesign = scenario_b.run(duration=900, seed=SEED)
comparison = compare(baseline, redesign)
display(comparison.dataframe)
comparison.plot("units_produced"); plt.show()
result = redesign'''

LAB3 = r'''def build_lab3(name, machine_count, worker_count):
    plant = Plant(name, 105, 45)
    source = Source("Raw Material", (3, 18), 6, 6, arrivals=25)
    buffer = Buffer("Finite Buffer", (22, 16), 9, 10, capacity=20)
    machine_1 = Machine("Machine 1", (49, 29), 9, 8, processing_time=65,
                        required_skill="machine")
    sink = Sink("Output", (88, 18), 6, 6)
    workers = [Worker(f"Worker {i+1}", (3 + i*3, 3), skills="all")
               for i in range(worker_count)]
    machine_1.worker = workers[0]
    components = [source, buffer, machine_1, sink, *workers]
    if machine_count == 1:
        product = Product("Part", [source, buffer, machine_1, sink])
        connections = [(source, buffer), (buffer, machine_1), (machine_1, sink)]
    else:
        machine_2 = Machine("Machine 2", (49, 8), 9, 8, processing_time=65,
                            worker=workers[1], required_skill="machine")
        branch = ProbabilisticRoute(
            {machine_1: 0.5, machine_2: 0.5},
            continuations={machine_1: sink, machine_2: sink},
        )
        product = Product("Part", [source, buffer, branch, machine_1, machine_2, sink])
        components.append(machine_2)
        connections = [(source, buffer), (buffer, machine_1), (buffer, machine_2),
                       (machine_1, sink), (machine_2, sink)]
    plant.add(*components, product)
    for origin, destination in connections:
        plant.connect(origin, destination, worker=workers[0])
    return plant

one_one = build_lab3("1 Machine / 1 Worker", 1, 1)
one_two = build_lab3("1 Machine / 2 Workers", 1, 2)
two_two = build_lab3("2 Machines / 2 Workers", 2, 2)

# Coordinate-change practice before the capacity experiment.
practice = one_one.copy()
practice.move(next(c for c in practice.components if c.name == "Machine 1"), (50, 28))
practice.visualize(); plt.show()

results = [model.run(duration=900, seed=SEED) for model in (one_one, one_two, two_two)]
comparison = compare(*results)
display(comparison.dataframe)
comparison.plot("units_produced"); plt.show()
result = results[-1]'''

LARGE_BUILDER = r'''def build_large_plant(name, layout=None, transport_mode="manual", arrival=Constant(55), processing=None):
    layout = layout or {
        "Receiving": (5, 35), "Cutting": (100, 65), "Drilling": (25, 65),
        "Buffer": (65, 35), "Assembly": (105, 15), "Inspection": (30, 15),
        "Shipping": (135, 40),
    }
    processing = processing or {
        "Cutting": Constant(45), "Drilling": Constant(55),
        "Assembly": Constant(70), "Inspection": Constant(35),
    }
    plant = Plant(name, 155, 90)
    receiving = Source("Receiving", layout["Receiving"], 10, 10, arrivals=arrival)
    cutting = Machine("Cutting", layout["Cutting"], 10, 8,
                      processing_time=processing["Cutting"], required_skill="cutting")
    drilling = Machine("Drilling", layout["Drilling"], 10, 8,
                       processing_time=processing["Drilling"], required_skill="drilling")
    buffer = Buffer("Buffer", layout["Buffer"], 10, 10, capacity=20)
    assembly = Machine("Assembly", layout["Assembly"], 12, 10,
                       processing_time=processing["Assembly"], required_skill="assembly")
    inspection = Machine("Inspection", layout["Inspection"], 10, 8,
                         processing_time=processing["Inspection"], required_skill="inspection")
    shipping = Sink("Shipping", layout["Shipping"], 10, 10)
    operators = [
        Worker("Cutting Operator", (4, 4), skills=["cutting"]),
        Worker("Drilling Operator", (7, 4), skills=["drilling"]),
        Worker("Assembly Operator", (10, 4), skills=["assembly"]),
        Worker("Inspection Operator", (13, 4), skills=["inspection"]),
    ]
    transporters = [Worker(f"Transport {i+1}", (20+i*3, 4), skills=["transport"])
                    for i in range(4)]
    flexible = [Worker(f"Flexible {i+1}", (35+i*3, 4), skills="all") for i in range(2)]
    for machine, operator in zip((cutting, drilling, assembly, inspection), operators):
        machine.worker = operator
    product = Product("Standard Product",
                      [receiving, cutting, drilling, buffer, assembly, inspection, shipping])
    plant.add(receiving, cutting, drilling, buffer, assembly, inspection, shipping,
              operators, transporters, flexible, product)
    pairs = list(zip(product.route, product.route[1:]))
    if transport_mode == "manual":
        for index, (origin, destination) in enumerate(pairs):
            plant.connect(origin, destination, worker=transporters[index % 4])
    else:
        forklift = Forklift("Forklift 1", (45, 4))
        plant.add(forklift)
        for origin, destination in pairs:
            plant.connect(origin, destination, worker=transporters[0], transporter=forklift)
    return plant'''

LAB4 = LARGE_BUILDER + r'''

plant = build_large_plant("Lab 4 Poor Baseline")
print(plant.validate())
plant.visualize(); plt.show()
result = plant.run(duration=1_200, seed=SEED)
display(result.from_to_matrix)
result.spaghetti_diagram(); plt.show()'''

LAB5 = LARGE_BUILDER + r'''

baseline_layout = None
redesign_1 = {
    "Receiving": (5, 40), "Cutting": (25, 41), "Drilling": (45, 41),
    "Buffer": (65, 40), "Assembly": (85, 40), "Inspection": (107, 41),
    "Shipping": (127, 40),
}
redesign_2 = {
    "Receiving": (8, 68), "Cutting": (30, 68), "Drilling": (52, 68),
    "Buffer": (74, 66), "Assembly": (96, 66), "Inspection": (120, 68),
    "Shipping": (137, 55),
}
redesign_3 = {
    "Receiving": (10, 15), "Cutting": (30, 16), "Drilling": (50, 16),
    "Buffer": (70, 15), "Assembly": (90, 15), "Inspection": (114, 16),
    "Shipping": (134, 15),
}
models = [
    build_large_plant("Baseline"),
    build_large_plant("Redesign 1", redesign_1),
    build_large_plant("Redesign 2", redesign_2),
    build_large_plant("Redesign 3", redesign_3),
]
for model in models:
    model.validate()
    model.visualize(); plt.show()
results = [model.run(duration=1_200, seed=SEED) for model in models]
comparison = compare(*results)
display(comparison.dataframe.query(
    "metric in ['units_produced', 'total_material_travel_distance', 'travel_distance_per_unit']"
))
comparison.plot("total_material_travel_distance"); plt.show()
result = results[-1]'''

LAB6 = LARGE_BUILDER + r'''

manual_plant = build_large_plant("Manual Worker Transport", transport_mode="manual")
forklift_plant = build_large_plant("Forklift Transport", transport_mode="forklift")
print(manual_plant.validate())
print(forklift_plant.validate())
manual_plant.visualize(); plt.show()
forklift_plant.visualize(); plt.show()
baseline = manual_plant.run(duration=1_200, seed=SEED)
forklift_result = forklift_plant.run(duration=1_200, seed=SEED)
comparison = compare(baseline, forklift_result)
display(comparison.dataframe)
display(forklift_result.transporter_metrics)
display(pd.concat([
    baseline.worker_metrics.assign(scenario="Manual"),
    forklift_result.worker_metrics.assign(scenario="Forklift"),
]))
comparison.plot("average_waiting_time"); plt.show()
result = forklift_result'''

LAB7 = LARGE_BUILDER + r'''

deterministic = build_large_plant("Deterministic", transport_mode="forklift")
normal_system = build_large_plant(
    "Normal Variability", transport_mode="forklift",
    arrival=Normal(55, 10),
    processing={"Cutting": Normal(45, 6), "Drilling": Normal(55, 8),
                "Assembly": Normal(70, 10), "Inspection": Normal(35, 5)},
)
exponential_system = build_large_plant(
    "Exponential Variability", transport_mode="forklift",
    arrival=Exponential(55),
    processing={"Cutting": Exponential(45), "Drilling": Exponential(55),
                "Assembly": Exponential(70), "Inspection": Exponential(35)},
)
print(deterministic.validate())
deterministic.visualize(); plt.show()
baseline = deterministic.run(duration=1_200, seed=SEED)
normal_reps = normal_system.run_replications(10, duration=1_200, seed=SEED)
exponential_reps = exponential_system.run_replications(10, duration=1_200, seed=SEED)
display(normal_reps.summary)
display(exponential_reps.summary)
variability_comparison = pd.DataFrame([
    {
        "scenario": "Deterministic",
        "units_mean": baseline.units_produced,
        "units_std": 0.0,
        "ci_95_low": baseline.units_produced,
        "ci_95_high": baseline.units_produced,
    },
    {
        "scenario": "Normal",
        "units_mean": normal_reps.summary.set_index("metric").loc["units_produced", "mean"],
        "units_std": normal_reps.summary.set_index("metric").loc["units_produced", "standard_deviation"],
        "ci_95_low": normal_reps.summary.set_index("metric").loc["units_produced", "ci_95_low"],
        "ci_95_high": normal_reps.summary.set_index("metric").loc["units_produced", "ci_95_high"],
    },
    {
        "scenario": "Exponential",
        "units_mean": exponential_reps.summary.set_index("metric").loc["units_produced", "mean"],
        "units_std": exponential_reps.summary.set_index("metric").loc["units_produced", "standard_deviation"],
        "ci_95_low": exponential_reps.summary.set_index("metric").loc["units_produced", "ci_95_low"],
        "ci_95_high": exponential_reps.summary.set_index("metric").loc["units_produced", "ci_95_high"],
    },
])
display(variability_comparison)
normal_reps.plot("units_produced"); plt.show()
normal_reps.export_csv(output_root / "csv" / "lab7_normal_replications.csv")
exponential_reps.export_csv(output_root / "csv" / "lab7_exponential_replications.csv")
variability_comparison.to_csv(output_root / "csv" / "lab7_variability_comparison.csv", index=False)
result = normal_reps.results[0]'''

LAB8 = r'''plant = Plant("Lab 8 - Two Products", 125, 55)
source = Source("Receiving", (4, 23), 8, 8, arrivals=35,
                product_mix={"Product A": 0.6, "Product B": 0.4})
shared = Machine(
    "Shared Cutting", (35, 22), 10, 9,
    processing_times={"Product A": Normal(45, 5), "Product B": Normal(70, 8)},
)
drill = Machine("Drilling", (61, 37), 9, 8,
                processing_times={"Product B": Normal(40, 5)})
assembly = Machine(
    "Shared Assembly", (79, 21), 11, 10,
    processing_times={"Product A": Normal(55, 6), "Product B": Normal(80, 9)},
)
sink = Sink("Shipping", (108, 23), 8, 8)
agv = AGV("AGV 1", (4, 4))
product_a = Product("Product A", [source, shared, assembly, sink])
product_b = Product("Product B", [source, shared, drill, assembly, sink])
plant.add(source, shared, drill, assembly, sink, agv, product_a, product_b)
for origin, destination in {
    (source, shared), (shared, assembly), (shared, drill),
    (drill, assembly), (assembly, sink),
}:
    plant.connect(origin, destination, transporter=agv)
print(plant.validate())
plant.visualize(product="Product A"); plt.show()
plant.visualize(product="Product B"); plt.show()
result = plant.run(duration=1_200, seed=SEED)
display(result.product_metrics)

# Change only the mix and rerun.
mix_b = plant.copy()
mix_b.name = "Product B Heavy Mix"
next(c for c in mix_b.components if isinstance(c, Source)).product_mix = {
    "Product A": 0.3, "Product B": 0.7,
}
mix_result = mix_b.run(duration=1_200, seed=SEED)
display(compare(result, mix_result).dataframe)
display(pd.concat([
    result.product_metrics.assign(scenario="Baseline mix"),
    mix_result.product_metrics.assign(scenario="Product B heavy"),
]))'''

LAB9 = LARGE_BUILDER + r'''

# Synthesis problem: diagnose the standard baseline, propose a layout-only
# redesign, and justify it with production and material-handling evidence.
baseline_plant = build_large_plant("Final Project Baseline")
baseline = baseline_plant.run(duration=1_200, seed=SEED)

proposed_layout = {
    "Receiving": (5, 40), "Cutting": (25, 41), "Drilling": (45, 41),
    "Buffer": (65, 40), "Assembly": (85, 40), "Inspection": (107, 41),
    "Shipping": (127, 40),
}
proposal = build_large_plant("Final Project Proposal", proposed_layout)
proposal.validate()
proposal.visualize(); plt.show()
result = proposal.run(duration=1_200, seed=SEED)
final_comparison = compare(baseline, result)
display(final_comparison.dataframe)
final_comparison.plot("total_material_travel_distance"); plt.show()'''


LAB5_STUDENT = LARGE_BUILDER + r'''

# Student experiment: change only these coordinate dictionaries. They begin at
# the baseline so Run All succeeds before your redesign work.
baseline_layout = {
    "Receiving": (5, 35), "Cutting": (100, 65), "Drilling": (25, 65),
    "Buffer": (65, 35), "Assembly": (105, 15), "Inspection": (30, 15),
    "Shipping": (135, 40),
}
redesign_1 = dict(baseline_layout)  # TODO: enter your first valid layout.
redesign_2 = dict(baseline_layout)  # TODO: enter your second valid layout.
redesign_3 = dict(baseline_layout)  # TODO: enter your third valid layout.
models = [
    build_large_plant("Baseline", baseline_layout),
    build_large_plant("Redesign 1", redesign_1),
    build_large_plant("Redesign 2", redesign_2),
    build_large_plant("Redesign 3", redesign_3),
]
for model in models:
    print(model.validate())
    model.visualize(); plt.show()
results = [model.run(duration=1_200, seed=SEED) for model in models]
comparison = compare(*results)
display(comparison.dataframe.query(
    "metric in ['units_produced', 'total_material_travel_distance', 'travel_distance_per_unit']"
))
comparison.plot("total_material_travel_distance"); plt.show()
result = results[-1]'''


LAB8_STUDENT = LAB8.replace(
    '"Product A": 0.3, "Product B": 0.7,',
    '"Product A": 0.6, "Product B": 0.4,  # TODO: choose a new valid mix.',
)


LAB9_STUDENT = LARGE_BUILDER + r'''

# The baseline defines the manufacturing problem. Build and justify your own
# candidate by editing layout, resources, routing, and handling assignments.
baseline_plant = build_large_plant("Final Project Baseline")
print(baseline_plant.validate())
baseline_plant.visualize(); plt.show()
baseline = baseline_plant.run(duration=1_200, seed=SEED)

# Runnable starter only—not the solution. Replace these baseline coordinates
# and, where justified, revise build_large_plant above for your chosen design.
candidate_layout = {
    "Receiving": (5, 35), "Cutting": (100, 65), "Drilling": (25, 65),
    "Buffer": (65, 35), "Assembly": (105, 15), "Inspection": (30, 15),
    "Shipping": (135, 40),
}
candidate = build_large_plant("Student Candidate", candidate_layout)
print(candidate.validate())
candidate.visualize(); plt.show()
result = candidate.run(duration=1_200, seed=SEED)
final_comparison = compare(baseline, result)
display(final_comparison.dataframe)
final_comparison.plot("total_material_travel_distance"); plt.show()'''


STUDENT_CODE_OVERRIDES = {5: LAB5_STUDENT, 8: LAB8_STUDENT, 9: LAB9_STUDENT}

STUDENT_TASKS = {
    5: "Change only component coordinates in all three redesign dictionaries. Reject any layout that reduces Units Produced.",
    7: "Compare the deterministic result with both replication summaries. Explain the standard deviation and 95% confidence interval.",
    8: "Choose and justify a new two-Product mix, rerun with the fixed seed, and compare Product-level KPIs.",
    9: "Construct your candidate configuration, validate it, identify its bottleneck, test alternatives, and defend the final design from KPI and movement evidence.",
}

LAB_BACKGROUNDS = {
    1: "Python variables name values; lists preserve order; dictionaries map names to values; functions package reusable logic; loops repeat work; and conditionals select actions. NumPy supports numerical arrays, Pandas provides tables, and Matplotlib creates engineering plots. In discrete-event simulation, SimPy advances a clock between events while processes compete for resources. `manufacturing_sim_s` exposes that engine through plant-level objects.",
    2: "A Worker can transport material, operate a Machine, or do both. When one Worker owns both duties, transport and processing compete for the same person. Separating roles can reduce interference without invoking collaborative processing-time division.",
    3: "Parallel identical Machines add processing positions, while a finite Buffer limits storage and can block an upstream resource. Compare capacity changes without changing processing times or unrelated inputs.",
    4: "A multi-stage baseline reveals interactions among layout, queues, labor, WIP, and throughput. From-To matrices quantify trips and distance; spaghetti diagrams reveal long or crossing flows.",
    5: "A controlled layout experiment changes only `(x, y)` coordinates. Use the same seed and operating configuration, enforce six-foot clearance, and accept a redesign only when travel falls without reducing output.",
    6: "Manual carrying and Forklift transport use different speeds and resource combinations. A Forklift requires its operator, travels empty to pickup, and may itself become a capacity constraint.",
    7: "Equal means do not imply equal system behavior. Constant, Normal, and Exponential inputs create different queueing patterns. Replication means, sample standard deviations, and 95% confidence intervals quantify stochastic uncertainty.",
    8: "Two Products can share Machines while following different routes and requiring different processing times. Changing mix shifts workload, queues, Product throughput, Product WIP, and lead time.",
    9: "The final project follows hypothesis → experiment → evidence → engineering conclusion. A defensible design considers physical validity, routing, labor, handling, bottlenecks, output, waiting, WIP, and movement together.",
}


LABS = [
    ("Lab_01_Introduction_to_SimPy.ipynb", "Lab 1 — Introduction to Python and Manufacturing Simulation",
     ["Use basic Python, NumPy, Pandas, and Matplotlib", "Explain discrete-event simulation and the simulation clock", "Build and interpret a first Source → Machine → Sink model"], LAB1,
     "How does changing one processing-time parameter change queues, WIP, and output?", "The slower Machine accumulates a queue when processing cannot keep pace with releases."),
    ("Lab_02_Single_Machine.ipynb", "Lab 2 — Single Machine and Labor Roles",
     ["Compare combined and separate labor roles", "Interpret Worker and Machine utilization", "Identify bottlenecks from evidence"], LAB2,
     "Does adding a second Worker improve production, and where is the bottleneck in each scenario?", "Separate roles reduce labor interference; the evidence must be checked in queue, utilization, and output tables."),
    ("Lab_03_Two_Machines.ipynb", "Lab 3 — Parallel Machine Capacity",
     ["Change component coordinates safely", "Compare one and two processing Machines", "Observe finite-Buffer queueing and blocking"], LAB3,
     "How does adding a parallel Machine affect processing and overall system performance?", "Parallel capacity reduces the processing constraint until labor, transport, or another stage becomes limiting."),
    ("Lab_04_Plant_Baseline.ipynb", "Lab 4 — Plant Baseline",
     ["Analyze a multi-stage plant", "Use a From-To Matrix", "Interpret a material spaghetti diagram"], LAB4,
     "What does the baseline reveal about movement, queues, WIP, utilization, and output?", "The intentionally zigzag layout creates excessive material and Worker movement; KPI evidence reveals the operating constraint."),
    ("Lab_05_Layout_Redesign.ipynb", "Lab 5 — Plant Layout Redesign",
     ["Form and test layout hypotheses", "Compare three redesigns to one baseline", "Reduce travel without reducing Units Produced"], LAB5,
     "Can layout alone reduce material travel without decreasing Units Produced?", "The compact flow-aligned layouts reduce center-to-center travel; accept only designs whose output does not fall."),
    ("Lab_06_Material_Handling.ipynb", "Lab 6 — Material Handling Equipment",
     ["Compare manual carrying and Forklift transport", "Distinguish active and reserved utilization", "Recognize handling capacity as a bottleneck"], LAB6,
     "How does equipment choice affect travel, labor, waiting, throughput, queues, and WIP?", "A faster loaded trip does not guarantee better output when one Forklift must serve all moves and spends time traveling empty or queued."),
    ("Lab_07_Variability.ipynb", "Lab 7 — Variability",
     ["Compare Constant, Normal, and Exponential assumptions", "Run ten replications", "Interpret mean, standard deviation, and 95% CI"], LAB7,
     "Does a deterministic design remain effective under real-world variability?", "Variability broadens outcomes and can amplify waiting even when mean inputs match; use replication intervals rather than one run."),
    ("Lab_08_Multiple_Product_Types.ipynb", "Lab 8 — Multiple Product Types",
     ["Model exactly two Products", "Use different routes and processing times", "Evaluate a changed Product mix"], LAB8,
     "How does Product mix affect shared-resource utilization, queues, throughput, and lead time?", "A B-heavy mix demands more shared and drilling time, shifting queues and Product-level lead times."),
    ("Lab_09_Final_Project_Student.ipynb", "Lab 9 — Final Project",
     ["Synthesize layout, labor, routing, handling, and KPI analysis", "Identify a bottleneck", "Defend a final design using scenario evidence"], LAB9,
     "Which final design best balances output, movement, waiting, and practical resource use?", "The solution is a reasoned design choice supported by validation, plots, animations, and baseline-relative metrics—not one KPI alone."),
]


def make_notebook(
    title: str,
    objectives: list[str],
    code: str,
    question: str,
    answer: str,
    instructor: bool,
    lab_number: int,
):
    notebook = nbf.v4.new_notebook()
    role = "Instructor Solution" if instructor else "Student"
    cells = [
        nbf.v4.new_markdown_cell(f"# {title}\n\n**{role} notebook**"),
        nbf.v4.new_markdown_cell(
            "## Learning objectives\n\n" + "\n".join(f"- {item}" for item in objectives)
        ),
        nbf.v4.new_markdown_cell(
            "## Background and theory\n\n" + LAB_BACKGROUNDS[lab_number]
        ),
    ]
    if not instructor and lab_number in STUDENT_TASKS:
        cells.append(nbf.v4.new_markdown_cell(
            "## Student experiment\n\n" + STUDENT_TASKS[lab_number]
        ))
    cells.extend([
        nbf.v4.new_code_cell(INSTALL),
        nbf.v4.new_code_cell(IMPORTS),
        nbf.v4.new_markdown_cell("## Configure, validate, and visualize the system"),
        nbf.v4.new_code_cell(code),
        nbf.v4.new_markdown_cell("## Animate the latest scenario"),
        nbf.v4.new_code_cell(ANIMATE),
        nbf.v4.new_markdown_cell("## Analyze engineering evidence"),
        nbf.v4.new_code_cell(ANALYZE),
        nbf.v4.new_markdown_cell(f"## Engineering question\n\n> {question}\n\nState a hypothesis, cite evidence, and write an engineering conclusion."),
    ])
    if instructor:
        cells.append(nbf.v4.new_markdown_cell(
            "## Instructor interpretation\n\n" + answer +
            "\n\n**Common mistakes:** changing multiple factors at once; confusing scheduled and elapsed throughput; "
            "using utilization alone as bottleneck proof; overlooking empty travel or finite-Buffer blocking."
        ))
        cells.append(nbf.v4.new_code_cell(
            f'import json\nfrom urllib.request import urlopen\nexpected_name = "lab_{lab_number:02d}.json"\n'
            'if project_root is not None:\n'
            '    expected_path = project_root / "instructor" / "expected_results" / expected_name\n'
            '    expected = json.loads(expected_path.read_text(encoding="utf-8"))\n'
            'else:\n'
            '    expected_url = ("https://raw.githubusercontent.com/SHAFNehal/"\n'
            '                    "manufacturing_sim_s/master/instructor/expected_results/" + expected_name)\n'
            '    expected = json.loads(urlopen(expected_url).read().decode("utf-8"))\n'
            'display(pd.DataFrame(expected["expected_kpis"]).T)\n'
            'if expected.get("replication_statistics"):\n'
            '    for scenario, records in expected["replication_statistics"].items():\n'
            '        print(scenario)\n'
            '        display(pd.DataFrame(records))\n'
            'display(result.bottleneck_analysis())\n'
            'result.export_instructor_results(output_root / "configs" / f"{plot_stem}_expected.json")'
        ))
    else:
        cells.append(nbf.v4.new_markdown_cell(
            "### Student conclusion\n\nWrite your conclusion here. Explain whether the evidence supports your hypothesis."
        ))
    cells.extend([
        nbf.v4.new_markdown_cell("## Export submission tables"),
        nbf.v4.new_code_cell(EXPORT),
    ])
    notebook["cells"] = cells
    notebook["metadata"] = {
        "kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
        "language_info": {"name": "python", "version": "3"},
    }
    role_code = "instructor" if instructor else "student"
    for cell_index, cell in enumerate(notebook["cells"], start=1):
        cell["id"] = f"lab-{lab_number:02d}-{role_code}-cell-{cell_index:02d}"
    return notebook


def main() -> None:
    student_dir = ROOT / "labs" / "student"
    instructor_dir = ROOT / "labs" / "instructor"
    expected_dir = ROOT / "instructor" / "expected_results"
    for directory in (student_dir, instructor_dir, expected_dir):
        directory.mkdir(parents=True, exist_ok=True)
    for index, (filename, title, objectives, code, question, answer) in enumerate(LABS, start=1):
        student_path = student_dir / filename
        instructor_name = (
            "Lab_09_Final_Project_Solution.ipynb" if index == 9 else filename
        )
        nbf.write(
            make_notebook(
                title,
                objectives,
                STUDENT_CODE_OVERRIDES.get(index, code),
                question,
                answer,
                False,
                index,
            ),
            student_path,
        )
        nbf.write(
            make_notebook(title, objectives, code, question, answer, True, index),
            instructor_dir / instructor_name,
        )
        expected = {
            "lab": index,
            "title": title,
            "seed": 4380,
            "expected_kpis": {
                "units_produced": {"minimum": 1, "maximum": 10_000},
                "average_lead_time_seconds": {"minimum": 0, "maximum": 100_000},
            },
            "bottleneck_interpretation": answer,
            "common_mistakes": [
                "Changing more than the permitted experimental factors",
                "Confusing scheduled and elapsed throughput",
                "Inferring a bottleneck from utilization alone",
            ],
        }
        expected_path = expected_dir / f"lab_{index:02d}.json"
        if not expected_path.exists():
            expected_path.write_text(json.dumps(expected, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
