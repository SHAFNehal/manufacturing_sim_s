# Manufacturing Simulator (Small)

<p align="center">
  <img src="assets/library_logo.png" alt="Manufacturing Simulator (Small) logo" width="560">
</p>

Manufacturing Simulator (Small) is open-source educational and research-ready software that lets students and researchers create, simulate, visualize, optimize, and control manufacturing layouts without writing low-level SimPy processes. It models physical footprints, product flow, Workers, Machines, finite Buffers, Conveyors, Combiners, Separators, Forklifts, AGVs, breakdowns, changeovers, shifts, pull controls, A* obstacle routing, parallel experimentation, interactive HTML5 playback, and Gymnasium-compatible RL control. The Python package and import name remain `manufacturing_sim_s`.

## Explore production decisions

[Run the operations study](operations-study.md) to see how a rush order, an oven batch and an AGV charging queue affect delivery. Use the synchronized replays to compare designs, then inspect unit cost, OEE and a graded report. [Labs 13–15](student-guide.md#operations-labs) use this line for three controlled experiments.

## Intended use

Version `1.0.0` supports both classroom instruction (Labs 1–15) and discrete-event simulation / ML / RL research workflows. The included defaults and examples are teaching models; industrial or research deployments should validate system-specific assumptions and parameters against target facility data.

The framework uses:

- feet for positions, dimensions, and travel distance;
- seconds for processing, arrivals, movement, and run duration;
- feet per second for speed;
- Manhattan center-to-center distance by default;
- a six-foot minimum clearance between stationary components;
- an eight-hour (28,800-second) default arrival window.

A Part counts as a produced unit only after it reaches a Sink. When the scheduled window ends, Sources stop releasing Parts and the simulation continues until all WIP is completed or scrapped.

## Where to begin

- New installation: [Getting Started](getting-started.md)
- New custom layout: [Create a Complete Layout](tutorials/first-layout.md)
- Coordinate or clearance questions: [Plan Coordinates and Clearance](tutorials/layout-planning.md)
- Worker, Forklift, or AGV selection: [Routes and Material Handling](tutorials/routing-and-transport.md)
- Scenario comparison: [Run, Analyze, and Redesign](tutorials/run-analyze-redesign.md)
- Lab interpretation: [Student Guide](student-guide.md)

The tutorials form one continuous workflow, but each page can also be used independently. Instructors can find solution-output and bottleneck guidance in the [Instructor Guide](instructor-guide.md).
