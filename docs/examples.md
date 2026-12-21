---
description: Try four interactive replays in your browser or download Python models for material handling, quality control and scenario comparison.
---

# Example gallery

Start with a question. The replays open in your browser, and each script below downloads a complete Python model.

## Can one operator tend two spindles?

Start with the [two-bracket script](examples/operator_tending.py) and [step-by-step tutorial](tutorials/machine-tending.md) to separate labor time from cutting time.

[Download the machine tending example](examples/machine_tending.py). Compare staffed and unattended cycles with tool replacements, service, dimensional inspection and carton replenishment. [Follow the worked results](machines.md).

## Replenish a machining cell

[Download the warehouse example](examples/warehouse.py) and [reconcile the stock ledger](inventory.md). Follow four blanks from an AS/RS to a line-side buffer and measure the impact of a short delivery.

## Watch a production line

[Open the assembly replay](demo/assembly.html). One vehicle carries brackets around a U, from Receiving at the upper left to Shipping at the lower left. Pause the run, select a bracket under **Explore run**, and press **Next**. Does the bracket spend more time traveling or waiting? [Build this model step by step](tutorials/first-layout.md).

## Follow two products through parallel cells

[Open the smart factory replay](demo/factory.html). Brackets and housings share Cutting and a buffer. Follow each product from the buffer to its own assembly cell and back to a shared shipping dock. Two vehicles share the floor. The dashed aisles give the A* planner extra waypoints. Vehicles can also use clear floor space.

## Compare two batch sizes

[Open the synchronized comparison](demo/batches.html). Two designs process the same 16-unit order book in batches of two or four. Drag the shared clock to 120 seconds, the rush order deadline. Compare the number of shipments, then scroll down to check mean lead time over five replications.

Read the [operations study](operations-study.md) for the batch rules, quality checks, charging model and cost calculations.

## Compare a pallet truck with a tugger train

[Download the two-cell study](examples/material_handling.py). A driver serves two automated storage racks, robot arms feed testers and one AMR handles shipping. [Investigate why fewer trips can still mean late deliveries](material-handling.md).

## Ship two roller sizes against customer orders

[Download the two-shift factory](examples/roller_orders.py). Follow tubes, bars, rings, seals and bearings through two assembly levels. Compare two supplier delivery times in the [planning guide](production-planning.md). Find out why the same shipment total can hide eight late rollers.

## Run an eight-hour roller factory

[Compare two bearing replenishment policies](demo/rollers.html). A conveyor roller needs a cut tube, a turned shaft and two bearings. Six people, a forklift and two automated tugs serve three feeder lines, a press, a spin tester and a packing station. The factory is a worked example with illustrative inputs.

The two shifts use the same seed. The first orders bearings when two remain. The second orders when twelve remain. Deliveries take 20 minutes. Follow the flow into the press to see why an empty bearing bin can leave tubes and shafts waiting even after production stops.

Run `uv run python examples/roller_factory.py` to generate the replays and reports in `outputs/animations/roller_factory/`. Compare the stock chart in `outputs/plots/roller_factory_inventory.png` with each policy’s `material_balance.csv` under `outputs/csv/roller_factory/`. The console separates shipments by shift end from the final total after work drains.

## Download a model

Run a downloaded file from your [configured Python environment](getting-started.md#set-up-python). In a cloned repository, the same scripts are in `examples/`.

```sh
uv run python examples/custom_layout.py
```

| Python script | Question to investigate |
| --- | --- |
| [Single machine](examples/single_machine.py) | What happens when parts arrive faster than a machine can process them? |
| [Assembly line](examples/custom_layout.py) | How do station positions affect material travel? |
| [Manual transport](examples/manual_worker_transport.py) | How much time does an operator spend carrying parts? |
| [Forklift](examples/forklift.py) | Why can a forklift wait even when the equipment is free? |
| [AGV](examples/agv.py) | How far does an automated vehicle travel empty? |
| [Rework](examples/rework.py) | How do repeat operations increase demand on a machine? |
| [Scrap](examples/scrap.py) | How much processing time goes into units that never ship? |
| [Variable arrivals](examples/stochastic_arrivals.py) | How much does output vary over ten replications? |
| [Two products](examples/multiple_products.py) | Which product spends longer at the shared mill? |
| [Roller factory](examples/roller_factory.py) | When should you replenish bearings to keep the assembly press supplied? |
| [Smart factory](examples/smart_factory_v1.py) | Where do changeovers, breakdowns and fleet dispatch affect flow? |
| [Operations study](examples/operations_study.py) | Which batch size balances order deadlines, unit cost and work in progress? |
| [Review a plant draft](examples/plant_draft.py) | How do measurement units, missing details and tool wear affect the run? |

The [draft walkthrough](plant-drafts.md) uses prepared answers and runs entirely offline after installation.

Use `plant.copy()` to keep a baseline before changing a layout or policy. Compare the same duration and seed first, then [run matched replications](operations-study.md#compare-designs) for a more reliable estimate.
