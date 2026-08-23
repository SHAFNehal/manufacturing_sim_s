# Manufacturing Simulator (Small)

<p align="center">
  <img src="logo/library_logo.png" alt="Manufacturing Simulator (Small) logo" width="560">
</p>

Manufacturing Simulator (Small) is open-source educational software for building and comparing manufacturing layouts. The provided version is intended for classroom instruction in manufacturing systems, discrete-event simulation, plant layout, and material handling. You place Sources, Machines, Buffers, Sinks, Workers, Forklifts, and AGVs on a floor plan; define product routes and handling assignments; then measure throughput, WIP, queues, utilization, lead time, and travel.

The software can be adapted for research, but it is not a research-ready or industrially validated model out of the box. Research users should extend the framework, validate assumptions against their system, and add any required domain-specific behavior. The Python package and import name remain `manufacturing_sim_s`.

Read the [online documentation](https://SHAFNehal.github.io/manufacturing_sim_s/) or build it locally with MkDocs.

## Installation

This repository uses [uv](https://docs.astral.sh/uv/) for Python environments and dependencies:

```powershell
git clone https://github.com/SHAFNehal/manufacturing_sim_s.git
cd manufacturing_sim_s
uv sync
```

To use the library from another uv-managed project:

```powershell
uv add "manufacturing-sim-s @ git+https://github.com/SHAFNehal/manufacturing_sim_s.git"
```

## Build Your First Layout

The example below creates a five-stage line with an autonomous AGV:

```python
from manufacturing_sim_s import AGV, Buffer, Machine, Plant, Product, Sink, Source

plant = Plant("Custom Assembly Line", width=145, height=60)

receiving = Source("Receiving", (5, 25), 10, 10, arrivals=75)
cutting = Machine("Cutting", (30, 25), 12, 10, processing_time=55)
wip = Buffer("WIP Buffer", (58, 23), 10, 14, capacity=8)
assembly = Machine("Assembly", (84, 25), 12, 10, processing_time=80)
shipping = Sink("Shipping", (120, 25), 10, 10)
agv = AGV("AGV 1", (5, 5), speed=6)

bracket = Product(
    "Bracket",
    [receiving, cutting, wip, assembly, shipping],
)

plant.add(receiving, cutting, wip, assembly, shipping, agv, bracket)
for origin, destination in zip(bracket.route, bracket.route[1:]):
    plant.connect(origin, destination, transporter=agv)

print(plant.validate())
plant.visualize(product=bracket)
result = plant.run(duration=3_600, seed=42)
result.report()
result.export_csv("outputs/csv/custom_layout")
```

The key distinction is:

- `Product.route` declares **where** each part goes.
- `Plant.connect` declares **how** the part travels between consecutive locations.

Times are seconds, floor dimensions and coordinates are feet, and speeds are feet per second. A component's `position=(x, y)` is its bottom-left corner. Travel is Manhattan center-to-center distance by default, and stationary footprints must remain inside the plant with at least six feet of clearance.

## Layout-Building Workflow

1. Draw the plant boundary and choose a distance model.
2. List each stationary footprint and its bottom-left coordinate.
3. Create Sources, Machines, Buffers, and Sinks.
4. Create each Product and order its physical route.
5. Assign manual carrying, a Forklift with driver, or an autonomous AGV to every route segment.
6. Call `plant.validate()` before running. Fix the actionable layout, routing, or skill message it reports.
7. Visualize the layout, run with a fixed seed, and inspect KPIs.
8. Use `plant.copy()` and `plant.move(...)` to test a redesign without changing the baseline.

Follow the documentation tutorials in order:

- [Tutorial overview](docs/tutorials/index.md)
- [Create a complete layout](docs/tutorials/first-layout.md)
- [Plan coordinates and clearance](docs/tutorials/layout-planning.md)
- [Configure routes and material handling](docs/tutorials/routing-and-transport.md)
- [Run, analyze, and redesign](docs/tutorials/run-analyze-redesign.md)

The same complete model is available as [`examples/custom_layout.py`](examples/custom_layout.py). Smaller focused models are indexed in [Examples](docs/examples.md), and every public class and method appears in the [API reference](docs/api-reference.md).

## Common Validation Fixes

| Message | What to change |
|---|---|
| Component is outside the Plant | Reduce its size or move its bottom-left coordinate inward. |
| Minimum clearance violation | Separate the two stationary footprint edges by at least `plant.clearance`. |
| Product flow requires a connection | Add `plant.connect(origin, destination, ...)` for that directed route segment. |
| Connection has no movement resource | Assign a Worker, Worker plus Forklift, or AGV. |
| Worker lacks a skill | Add `"transport"` for handling or the Machine's `required_skill`. |

## Results and Reuse

`result.headline_metrics` contains primary KPIs. Resource-specific tables include `machine_metrics`, `worker_metrics`, `transporter_metrics`, `buffer_metrics`, and `from_to_matrix`. Plot methods cover WIP, queues, production, utilization, lead time, machine states, travel, and spaghetti diagrams. Plot and animation legends are centered above the axes so they do not cover the layout or data.

Save a reusable layout with `plant.save_config("outputs/configs/layout.json")`, and restore it with `Plant.load_config(...)`. Runs stop new arrivals at the requested duration and continue until remaining WIP is completed or scrapped.

## Course Labs

Student notebooks run from a clean Google Colab or local Jupyter environment. The sequence progresses from basic SimPy through layout redesign, handling systems, variability, multiple products, and a student-owned final project. Browse [`labs/student/`](labs/student/) for student notebooks and [`labs/instructor/`](labs/instructor/) for paired solutions.

| Lab | Student notebook | Google Colab |
|---|---|---|
| 1. Introduction to SimPy | [Open notebook](labs/student/Lab_01_Introduction_to_SimPy.ipynb) | [![Open In Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/SHAFNehal/Simulation_experimentation/blob/master/labs/student/Lab_01_Introduction_to_SimPy.ipynb) |
| 2. Single Machine | [Open notebook](labs/student/Lab_02_Single_Machine.ipynb) | [![Open In Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/SHAFNehal/Simulation_experimentation/blob/master/labs/student/Lab_02_Single_Machine.ipynb) |
| 3. Parallel Machines | [Open notebook](labs/student/Lab_03_Two_Machines.ipynb) | [![Open In Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/SHAFNehal/Simulation_experimentation/blob/master/labs/student/Lab_03_Two_Machines.ipynb) |
| 4. Plant Baseline | [Open notebook](labs/student/Lab_04_Plant_Baseline.ipynb) | [![Open In Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/SHAFNehal/Simulation_experimentation/blob/master/labs/student/Lab_04_Plant_Baseline.ipynb) |
| 5. Layout Redesign | [Open notebook](labs/student/Lab_05_Layout_Redesign.ipynb) | [![Open In Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/SHAFNehal/Simulation_experimentation/blob/master/labs/student/Lab_05_Layout_Redesign.ipynb) |
| 6. Material Handling | [Open notebook](labs/student/Lab_06_Material_Handling.ipynb) | [![Open In Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/SHAFNehal/Simulation_experimentation/blob/master/labs/student/Lab_06_Material_Handling.ipynb) |
| 7. Variability | [Open notebook](labs/student/Lab_07_Variability.ipynb) | [![Open In Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/SHAFNehal/Simulation_experimentation/blob/master/labs/student/Lab_07_Variability.ipynb) |
| 8. Multiple Products | [Open notebook](labs/student/Lab_08_Multiple_Product_Types.ipynb) | [![Open In Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/SHAFNehal/Simulation_experimentation/blob/master/labs/student/Lab_08_Multiple_Product_Types.ipynb) |
| 9. Final Project | [Open notebook](labs/student/Lab_09_Final_Project_Student.ipynb) | [![Open In Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/SHAFNehal/Simulation_experimentation/blob/master/labs/student/Lab_09_Final_Project_Student.ipynb) |

## Development

```powershell
uv run pytest
uv run mkdocs serve
uv build
```

`uv run mkdocs build --strict` creates a directly browsable static copy under `site/`; opening `site/index.html` locally supports navigation to all pages. Use `uv run mkdocs serve` for live reload while editing documentation.

Source is under `src/manufacturing_sim_s/`, tests under `tests/`, examples under `examples/`, and generated files under `outputs/`. See the [changelog](CHANGELOG.md) for release history.

## License

Manufacturing Simulator (Small) is open-source software released under the [MIT License](LICENSE).

## Documentation Disclosure
All documentation for this project was created by GPT-5.6-Sol.
