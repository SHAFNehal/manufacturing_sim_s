# Manufacturing Simulator (Small)

<p align="center">
  <img src="logo/library_logo.png" alt="Manufacturing Simulator (Small) logo" width="560">
</p>

Manufacturing Simulator (Small) is an open-source Python library for discrete-event simulation of manufacturing plants. Build a layout, follow parts from receiving to shipping, and compare queues, throughput and cost across designs. The library runs locally without an AI model or API key.

Customize your plant with [local add-ons](docs/addons.md). Write your own operating rules and tests, or use the built-in AI support to draft them. You can also connect a local or commercial model to interpret drawings and explain simulation results.

**2.2 preview** — [Plan production](docs/production-planning.md) with timed releases, stock reservations and multi-level assembly orders. Build plants offline in **Create plant manually** or run the [two-shift roller factory](examples/roller_orders.py) in Python. Try the [warehouse example](examples/warehouse.py) to trace stock through AS/RS retrieval, forklift transfers and machining. The [inventory guide](docs/inventory.md) covers lot expiry, counts, quarantine and supplier performance. The preview is under test.

Choose from [13 equipment profiles](docs/machines.md) for machining, forming, assembly support, inspection and packaging. Start with the [two-bracket tutorial](docs/tutorials/machine-tending.md). Run the [machine tending example](examples/machine_tending.py) to compare two ways to staff a CNC cell.

**Version 2.1.0** adds [optional AI interpretation](docs/assistant.md#interpret-the-results) to the results page and printable reports. The simulator, desktop app, AI tools and local add-ons remain free under MIT. See the [release notes](CHANGELOG.md#210---2026-12-17) and [verification record](AI_SUPPORT_PLAN.md#verification-record).

## Choose a starting point

| Goal | Start here |
| --- | --- |
| Write Python or work in a notebook | [Build your first layout](#build-your-first-layout) · [AI project API](docs/ai-projects.md) |
| Add a custom operating rule | [Create and reuse a local add-on](docs/addons.md) |
| Teach a course | [24 labs](docs/labs.md) · [Instructor guide](docs/instructor-guide.md) |
| Run a simulation without coding | [Desktop setup and guided example](docs/assistant.md#try-a-guided-example) |
| Turn a drawing or description into a model | [Connect a local or commercial model](docs/assistant.md#connect-a-model) |
| Use an existing AI assistant | [Configure the MCP server](docs/assistant.md#connect-an-ai-assistant) |

## Install the Python library

For the standard Python workflow, use Python 3.10 or later, Git and uv.

```powershell
git clone https://github.com/SHAFNehal/manufacturing_sim_s.git
cd manufacturing_sim_s
uv sync
```

The `ai` extra adds model adapters and MCP. The `desktop` extra includes `ai` and the browser server. For reinforcement learning with Gymnasium, use the `rl` extra.

```powershell
uv sync --extra rl
```

To use the library from another uv-managed project:

```powershell
uv add "manufacturing-sim-s @ git+https://github.com/SHAFNehal/manufacturing_sim_s.git"
```

## Build Your First Layout

The example below creates a five-stage line with an autonomous AGV:

```python
from manufacturing_sim_s import AGV, Buffer, Machine, Plant, Product, Sink, Source

plant = Plant("Custom Assembly Line", width=100, height=64)

receiving = Source("Receiving", (7, 44), 10, 10, arrivals=75)
cutting = Machine("Cutting", (44, 44), 12, 10, processing_time=55)
wip = Buffer("WIP Buffer", (81, 25), 10, 14, capacity=8)
assembly = Machine("Assembly", (44, 10), 12, 10, processing_time=80)
shipping = Sink("Shipping", (7, 10), 10, 10)
agv = AGV("AGV 1", (10, 31), speed=6)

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
result.export_html("outputs/animations/assembly.html")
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
5. Choose a [material handling method](docs/material-handling.md) for each connection. Use manual carrying, a driver-operated vehicle, an autonomous carrier or a direct handoff.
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

| Message                             | What to change                                                                 |
| ----------------------------------- | ------------------------------------------------------------------------------ |
| Component is outside the Plant      | Reduce its size or move its bottom-left coordinate inward.                     |
| Minimum clearance violation         | Separate the two stationary footprint edges by at least `plant.clearance`.     |
| Product flow requires a connection  | Add `plant.connect(origin, destination, ...)` for that directed route segment. |
| Connection has no movement resource | Assign a worker or carrier, or use a direct handoff.                                 |
| Worker lacks a skill                | Add `"transport"` for handling or the Machine's `required_skill`.              |

## Results, Interactive Viewer, and Research Tools

`result.headline_metrics` contains primary KPIs. Resource-specific tables include `machine_metrics`, `worker_metrics`, `transporter_metrics`, `buffer_metrics`, and `from_to_matrix`. Plot methods cover WIP, queues, production, utilization, lead time, machine states, Gantt charts (`result.plot_gantt()`), Welch warm-up diagnostics (`replications.welch_plot()`), travel, and spaghetti diagrams.

Export a self-contained replay or a printable report. Both embed the original Manufacturing Simulator (Small) logo.

```python
result.export_html("outputs/animations/smart_factory_v1.html")
result.export_report("outputs/report.html")
result.view()  # exports and opens in default browser
```

For experimentation, optimization, and ML/RL research:

- Run parallel factorial or Latin Hypercube sweeps with `Experiment(...)` and derivative-free search with `Optimizer(...)`.
- Use `PlantEnv(plant, mode="event", obs_mode="vector")` for Gymnasium-compatible training. Other options include interval control, graph observations, action masking and transition export.
- Run [`examples/material_handling.py`](examples/material_handling.py) to compare an electric pallet truck and a tugger train feeding two automated test cells.
- Run [`examples/smart_factory_v1.py`](examples/smart_factory_v1.py) for a demonstration of parallel assembly cells and shared AGVs.

For models with project add-ons, use **Export project** to preserve pinned rules and run records. For supported standalone models, save a reusable layout with `plant.save_config("outputs/configs/layout.json")`, and restore it with `Plant.load_config(...)`. Runs stop new arrivals at the requested duration and process remaining events. Check `result.stalls` for unfinished work, including incomplete batches.

## Try the local app

From the project root, run these commands with [uv](https://docs.astral.sh/uv/).

```sh
uv sync --locked --extra desktop
uv run --no-sync manufacturing-sim-s app
```

Choose **Try an example** → **Use prepared answers**. Set the shift length to **0.25 hours**, review the layout and assumptions, then approve and run. Expect **15 shipments**. Open the replay and report in your browser. The drawing interpretation is prepared and the simulation runs locally. No model or API key is required.

For your own drawings, connect a vision model through Ollama, OpenAI, Anthropic, Google Gemini or an OpenAI-compatible endpoint. A text-only model can work from a description. The assistant asks about missing inputs. You can correct the draft, inspect the preview and approve it before running. Keep a baseline to compare changes with matched seeds or evaluate a bounded set of design choices.

To interpret a run, connect a model and select **Generate AI analysis after simulation** before approval. The option starts unchecked for every run. The model receives metrics, equipment names, costs and any shipment target. [Python examples](docs/ai-projects.md#interpret-a-run-with-a-model) cover existing results and new runs.

**Data sharing** · Local projects default to `~/.manufacturing_sim_s/projects`. A selected remote provider receives the content needed for your request. Check its data handling terms before sharing plant drawings. An external MCP client controls its own model connections.

To try draft review and tool wear directly in Python, run `uv run --extra ai python examples/plant_draft.py`. The [worked example](docs/plant-drafts.md) explains the ten-minute run and output files.

## Operations study

Run `uv run python examples/operations_study.py` to compare production batches and generate an interactive replay, a replicated scenario dashboard and a graded report. See the [operations guide](docs/operations-study.md) for formulas, defaults and worked examples.

**Existing models now use traffic reservations and AGV charging by default.** These constraints can change simulation times. For a comparison without them, set `plant.operations.traffic = False` and `plant.operations.battery = False` before running.

## Course Labs

Choose a topic from the [course catalog](docs/labs.md). Each lab pairs a student notebook with an instructor solution. See the [student guide](docs/student-guide.md) for setup and submissions and the [instructor guide](docs/instructor-guide.md) for reference checks.

| Lab | Topic | Student | Instructor | Environment |
| --- | --- | --- | --- | --- |
| 01 | Python and SimPy | [Notebook](labs/student/Lab_01_Introduction_to_SimPy.ipynb) | [Solution](labs/instructor/Lab_01_Introduction_to_SimPy.ipynb) | [Colab](https://colab.research.google.com/github/SHAFNehal/manufacturing_sim_s/blob/master/labs/student/Lab_01_Introduction_to_SimPy.ipynb) |
| 02 | Single machine | [Notebook](labs/student/Lab_02_Single_Machine.ipynb) | [Solution](labs/instructor/Lab_02_Single_Machine.ipynb) | [Colab](https://colab.research.google.com/github/SHAFNehal/manufacturing_sim_s/blob/master/labs/student/Lab_02_Single_Machine.ipynb) |
| 03 | Parallel capacity | [Notebook](labs/student/Lab_03_Two_Machines.ipynb) | [Solution](labs/instructor/Lab_03_Two_Machines.ipynb) | [Colab](https://colab.research.google.com/github/SHAFNehal/manufacturing_sim_s/blob/master/labs/student/Lab_03_Two_Machines.ipynb) |
| 04 | Plant baseline | [Notebook](labs/student/Lab_04_Plant_Baseline.ipynb) | [Solution](labs/instructor/Lab_04_Plant_Baseline.ipynb) | [Colab](https://colab.research.google.com/github/SHAFNehal/manufacturing_sim_s/blob/master/labs/student/Lab_04_Plant_Baseline.ipynb) |
| 05 | Layout redesign | [Notebook](labs/student/Lab_05_Layout_Redesign.ipynb) | [Solution](labs/instructor/Lab_05_Layout_Redesign.ipynb) | [Colab](https://colab.research.google.com/github/SHAFNehal/manufacturing_sim_s/blob/master/labs/student/Lab_05_Layout_Redesign.ipynb) |
| 06 | Material handling | [Notebook](labs/student/Lab_06_Material_Handling.ipynb) | [Solution](labs/instructor/Lab_06_Material_Handling.ipynb) | [Colab](https://colab.research.google.com/github/SHAFNehal/manufacturing_sim_s/blob/master/labs/student/Lab_06_Material_Handling.ipynb) |
| 07 | Variability | [Notebook](labs/student/Lab_07_Variability.ipynb) | [Solution](labs/instructor/Lab_07_Variability.ipynb) | [Colab](https://colab.research.google.com/github/SHAFNehal/manufacturing_sim_s/blob/master/labs/student/Lab_07_Variability.ipynb) |
| 08 | Product mix | [Notebook](labs/student/Lab_08_Multiple_Product_Types.ipynb) | [Solution](labs/instructor/Lab_08_Multiple_Product_Types.ipynb) | [Colab](https://colab.research.google.com/github/SHAFNehal/manufacturing_sim_s/blob/master/labs/student/Lab_08_Multiple_Product_Types.ipynb) |
| 09 | Design project | [Notebook](labs/student/Lab_09_Final_Project_Student.ipynb) | [Solution](labs/instructor/Lab_09_Final_Project_Solution.ipynb) | [Colab](https://colab.research.google.com/github/SHAFNehal/manufacturing_sim_s/blob/master/labs/student/Lab_09_Final_Project_Student.ipynb) |
| 10 | Industrial operations | [Notebook](labs/student/Lab_10_Industrial_Operations.ipynb) | [Solution](labs/instructor/Lab_10_Industrial_Operations.ipynb) | [Colab](https://colab.research.google.com/github/SHAFNehal/manufacturing_sim_s/blob/master/labs/student/Lab_10_Industrial_Operations.ipynb) |
| 11 | Fleet optimization | [Notebook](labs/student/Lab_11_Spatial_Routing_and_Optimization.ipynb) | [Solution](labs/instructor/Lab_11_Spatial_Routing_and_Optimization.ipynb) | [Colab](https://colab.research.google.com/github/SHAFNehal/manufacturing_sim_s/blob/master/labs/student/Lab_11_Spatial_Routing_and_Optimization.ipynb) |
| 12 | Policy control | [Notebook](labs/student/Lab_12_ML_and_RL_Control.ipynb) | [Solution](labs/instructor/Lab_12_ML_and_RL_Control.ipynb) | [Colab](https://colab.research.google.com/github/SHAFNehal/manufacturing_sim_s/blob/master/labs/student/Lab_12_ML_and_RL_Control.ipynb) |
| 13 | Orders and batches | [Notebook](labs/student/Lab_13_Orders_and_Batches.ipynb) | [Solution](labs/instructor/Lab_13_Orders_and_Batches.ipynb) | [Colab](https://colab.research.google.com/github/SHAFNehal/manufacturing_sim_s/blob/master/labs/student/Lab_13_Orders_and_Batches.ipynb) |
| 14 | Traffic and charging | [Notebook](labs/student/Lab_14_Traffic_and_Charging.ipynb) | [Solution](labs/instructor/Lab_14_Traffic_and_Charging.ipynb) | [Colab](https://colab.research.google.com/github/SHAFNehal/manufacturing_sim_s/blob/master/labs/student/Lab_14_Traffic_and_Charging.ipynb) |
| 15 | Economics and OEE | [Notebook](labs/student/Lab_15_Economics_and_Assessment.ipynb) | [Solution](labs/instructor/Lab_15_Economics_and_Assessment.ipynb) | [Colab](https://colab.research.google.com/github/SHAFNehal/manufacturing_sim_s/blob/master/labs/student/Lab_15_Economics_and_Assessment.ipynb) |
| 16 | Guided simulation | [Notebook](labs/student/Lab_16_Guided_Simulation.ipynb) | [Solution](labs/instructor/Lab_16_Guided_Simulation.ipynb) | Local kernel |
| 17 | Sketch review | [Notebook](labs/student/Lab_17_Sketch_Review.ipynb) | [Solution](labs/instructor/Lab_17_Sketch_Review.ipynb) | Local kernel |
| 18 | Model providers | [Notebook](labs/student/Lab_18_Model_Providers.ipynb) | [Solution](labs/instructor/Lab_18_Model_Providers.ipynb) | Local kernel |
| 19 | Bottleneck evidence | [Notebook](labs/student/Lab_19_Evidence.ipynb) | [Solution](labs/instructor/Lab_19_Evidence.ipynb) | Local kernel |
| 20 | Design optimization | [Notebook](labs/student/Lab_20_Optimization.ipynb) | [Solution](labs/instructor/Lab_20_Optimization.ipynb) | Local kernel |
| 21 | Tool wear | [Notebook](labs/student/Lab_21_Extension.ipynb) | [Solution](labs/instructor/Lab_21_Extension.ipynb) | Local kernel |
| 22 | Cleaning rule | [Notebook](labs/student/Lab_22_Equipment_Rule.ipynb) | [Solution](labs/instructor/Lab_22_Equipment_Rule.ipynb) | Local kernel |
| 23 | Reusable add-ons | [Notebook](labs/student/Lab_23_Reusable_Addons.ipynb) | [Solution](labs/instructor/Lab_23_Reusable_Addons.ipynb) | Local kernel |
| 24 | Assembly orders | [Notebook](labs/student/Lab_24_Assembly_Orders.ipynb) | [Solution](labs/instructor/Lab_24_Assembly_Orders.ipynb) | Local kernel |

For a local environment that covers all 24 labs, run `uv sync --extra ai`. No model or API key is required. The [operations study](docs/operations-study.md) uses seed 42. The course exercises on the same oven line start with seed 4380.

## Development

```powershell
uv run pytest
uv run mkdocs build --strict
uv build
```

`uv run mkdocs build --strict` creates a directly browsable static copy under `site/`; opening `site/index.html` locally supports navigation to all pages. Use `uv run mkdocs serve` for live reload while editing documentation. The site build runs the example models in `tools/docs_site.py`, bundles the student notebooks and scripts, and generates the offline search index. Rebuild after changing examples or notebooks.

For platform packaging, browser checks and live provider evaluation, follow the [verification record](AI_SUPPORT_PLAN.md#verification-record). The [public site](https://SHAFNehal.github.io/manufacturing_sim_s/) reflects the last deployment.

Source is under `src/manufacturing_sim_s/`, tests under `tests/`, examples under `examples/`, and generated files under `outputs/`. See the [changelog](CHANGELOG.md) for release history.

## License

Manufacturing Simulator (Small) is open-source software released under the [MIT License](LICENSE).

## Documentation Disclosure

All documentation for this project was created by GPT-6.3-Astra.
