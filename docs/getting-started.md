---
description: Run a 20-part manufacturing model, export a browser replay and see what changes when cutting time falls by 15 seconds.
---

# Getting started

Manufacturing Simulator (Small) is a free, MIT-licensed Python library for discrete-event simulation. You can build a plant, run experiments and export interactive replays and reports entirely on your computer without an AI service.

A bracket arrives every 30 seconds. Cutting takes 45 seconds. When will the last bracket reach shipping? Run the model below, then change one number to see when the queue starts to shrink.

To see a larger line first, [open the assembly replay](demo/assembly.html) in your browser. For a guided notebook, [download Lab 1](labs/student/Lab_01_Introduction_to_SimPy.ipynb).

## Set up Python

Use Python 3.10 or later, Git and [uv](https://docs.astral.sh/uv/). The following commands download the project, install the locked dependencies and run the first example.

```sh
git clone https://github.com/SHAFNehal/manufacturing_sim_s.git
cd manufacturing_sim_s
uv sync
uv run python examples/single_machine.py
```

If you already have a uv project, add the library there with this command.

```sh
uv add "manufacturing-sim-s @ git+https://github.com/SHAFNehal/manufacturing_sim_s.git"
```

Prefer a browser walkthrough? [Try the desktop example](assistant.md#try-a-guided-example) without a model. For [project add-ons](addons.md) or the optional [AI workflow](ai-projects.md), install the `ai` extra with `uv sync --extra ai`. The `desktop` extra includes `ai`.

## Build a three-station line

Save this as `first_line.py` in your project. The source releases brackets, the cutting machine processes them, and the sink counts shipments. An automated guided vehicle (AGV) handles both trips.

```python
from manufacturing_sim_s import AGV, Machine, Plant, Product, Sink, Source

plant = Plant("First line", width=70, height=30)
receiving = Source("Receiving", (2, 10), 5, 5, arrivals=30)
cutting = Machine("Cutting", (24, 9), 8, 7, processing_time=45)
shipping = Sink("Shipping", (50, 10), 5, 5)
vehicle = AGV("AGV 1", (2, 2))

bracket = Product("Bracket", [receiving, cutting, shipping])
plant.add(receiving, cutting, shipping, vehicle, bracket)
plant.connect(receiving, cutting, transporter=vehicle)
plant.connect(cutting, shipping, transporter=vehicle)

print(plant.validate())
run = plant.run(duration=600, seed=42)
print(run.units_produced, round(run.average_lead_time, 1))
print(run.export_html("outputs/animations/first_line.html"))
```

Run the file, then open the HTML path it prints.

```sh
uv run python first_line.py
```

The product route gives the order of operations. Each `plant.connect` call assigns a way to move between stations. Using the same vehicle for both trips means it can be busy when a part is ready.

## Read the replay

Expect **20 shipments** and **199.2 seconds** of average lead time. Open **Explore run**, select Cutting and watch the queue. Select a bracket and use **Next** to follow its history.

The first bracket enters at time zero. The last enters at 570 seconds. The 600-second arrival window ends while the machine still has work. The final shipment reaches the sink at about 914 seconds.

## Try a faster machine

Change only `processing_time=45` to `processing_time=30`, then rerun the file. The same 20 brackets ship in both cases.

| Measure | 45 s cutting | 30 s cutting |
| --- | ---: | ---: |
| Mean lead time | 199.2 s | 46.0 s |
| Mean work in progress | 4.36 parts | 1.48 parts |
| Time of final shipment | 913.6 s | 620.1 s |

Faster cutting reduces the time brackets spend waiting. Travel and competition for the vehicle still account for some of the remaining 46 seconds.

## Model conventions

- Use feet for lengths, seconds for time and feet per second for speed.
- Set each footprint's position at its bottom-left corner. Leave at least six feet between stationary footprints by default.
- Travel uses Manhattan distance between centers unless you choose another distance model. Traffic reservations and AGV battery constraints are enabled by default.
- A unit counts as produced when it reaches a sink. Check `run.stalls` if you expected more shipments.

Next, [build the five-station assembly line](tutorials/first-layout.md), [compare operator assignments](tutorials/machine-tending.md) or [choose another experiment](examples.md). The supplied defaults are teaching assumptions. Validate them against measured data before applying the results to a real facility.
