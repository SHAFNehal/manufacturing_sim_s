# Material handling

## Does a milk run improve delivery?

[Download the two-cell study](examples/material_handling.py) or run it from the repository root.

```sh
uv run python examples/material_handling.py
```

Open `outputs/animations/material_handling/comparison.html`. Each scenario folder contains a saved plant, replay, report and CSV results.

Every three minutes, kitting releases two totes for each of two test cells. The four totes are due at shipping before the next wave, including testing and outbound travel. Each rack has four slots and one shuttle. An arm feeds each tester, gravity rollers carry tested totes to pickup, and one AMR serves both cells. The study stops releasing work after ten waves and drains all remaining work.

| Feeder | Trips | Total feeder travel (ft) | Handling (s) | Totes shipped | On time |
|---|---:|---:|---:|---:|---:|
| Electric pallet truck | 40 | 5,225.25 | 400 | 40 | 20 |
| Four-place tugger | 10 | 1,743 | 400 | 40 | 11 |

Both feeders move at 5 ft/s and spend five seconds per tote at each end. The tugger loads all four before departing, then visits the left rack and the right rack. Fewer trips save distance, but the arrival pattern also changes. At 180 seconds, check the first four totes in the replay. Compare the orders and parts CSV files to see which deliveries missed their deadlines. Try a second outbound AMR or stagger the releases and rerun before deciding which feeder to use. These are illustrative model results.

## Assign an operator and handlers

Choose the operating mode on each piece of equipment. A worker is shared across all assigned tasks. A worker busy driving a vehicle cannot simultaneously run a machine or load another vehicle.

| Mode | Worker requirements |
|---|---|
| `manual` | Assign a dedicated `operator` or provide a connection worker for a mobile carrier. The operator stays reserved through unloading. A lift also calls its operator for the empty return. |
| `semi_automatic` | Set `loading_worker`, `unloading_worker` or both. Travel is autonomous. Each handler is called at the relevant stop and released after that operation. |
| `automatic` | The equipment operates without a crew. Set this mode explicitly for an automated overhead crane. |

Overhead cranes default to manual. Rail-guided vehicles and vertical lifts default to automatic. All three accept every mode. Forklifts, pallet jacks, electric pallet trucks, carts and tuggers always require a driver. AGVs, AMRs and robot arms support automatic and semi-automatic operation. AS/RS, powered conveyors, gravity rollers and chutes run without an operator. Model manual transfers to and from those stages with a worker on the connecting route.

### Worked example with one crane operator and one rigger

```python
from manufacturing_sim_s import OverheadCrane, Plant, Product, Sink, Source, Worker

plant = Plant("Hoist cell", 60, 40)
dock = Source("Dock", (4, 10), 4, 4, arrivals=100)
line = Sink("Line", (24, 10), 4, 4)
operator = Worker("Sam", (5.25, 11.25), skills=["crane_operator"])
rigger = Worker("Lee", (5.25, 11.25), speed=5, skills=["rigging"])
bridge = OverheadCrane(
    "Bridge", (4.5, 9.5), speed=5, operating_mode="manual",
    operator=operator, loading_worker=rigger, unloading_worker=rigger,
    load_time=2, unload_time=3,
)
plant.add(dock, line, Product("Casting", [dock, line]))
plant.connect(dock, line, transporter=bridge)
run = plant.run(1, event_log=True)
assert run.parts[0].completion_time == 13
```

The lift takes two seconds to load. The hook travels 20 feet in four seconds. At discharge, Lee is called again and walks 20 feet in four seconds. Unloading takes three seconds. Sam remains reserved for all 13 seconds, of which nine count as active motion or handling. The operator follows the moving hook in the replay. The simulator does not model separate cab and pendant positions.

### Qualifications and timing

- A worker with the default `skills="all"` can perform any role. To enforce qualifications, give workers explicit skill lists. The default operator skills for cranes, rail vehicles and lifts are `crane_operator`, `rail_operator` and `lift_operator`. Crane handlers need `rigging`. Other handlers need `transport`.
- Forklifts, manual pallet jacks, electric pallet trucks and tuggers accept `forklift_operator`, `pallet_jack_operator`, `pallet_truck_operator` and `tugger_operator`, respectively. Existing workers with `transport` can also drive these vehicles. Hand carts use `transport`. To require a specific qualification, set `operator_skill` explicitly on the equipment.
- Use positive `load_time` and `unload_time` for the roles you assign. A single person can cover both handling stages. The full-trip operator and a separately assigned handler must be different people. The engine checks for circular dependencies between operators and handlers before running.
- A worker starts a task on shift and finishes it through any break. Each handling call includes travel to the stop. Waiting for a handler increases transport time. The carrier's `handling_time` counts the actual load and unload durations.
- Saved Python plant JSON from before operating modes retains automatic crane operation. When reviewing an older editable draft with an unspecified crane mode, select `automatic` to retain that behavior or assign an operator.

## Choose a carrier

A carrier moves between route locations. Connect it using `transporter=vehicle`. For driver-operated equipment use `worker=driver` on the connection or `operator=driver` on the vehicle. The driver walks to the vehicle, then stays assigned through pickup, travel and unloading. A single worker can serve several forklifts, one trip at a time. For a vehicle pool, supply the driver on the connection with `pool=fleet, worker=driver`.

A trip can start only when both the driver and vehicle are available. The driver's shift schedule takes precedence over the plant schedule. Without either schedule, the driver can start at any time. A trip already underway finishes through unloading even if a break starts. Optional return-to-home travel requires the driver too. If the driver is busy or off shift at parking time, the vehicle stays where it is.

| Class | Driver | Default ft/s | Capacity | Load / unload seconds per part | Behavior |
|---|---|---:|---:|---:|---|
| `Forklift` | Yes | 8 | 1 | 0 / 0 | Shared driver and vehicle reservation |
| `PalletJack` | Yes | 3 | 1 | 8 / 6 | Manual pallet transfers |
| `ElectricPalletTruck` | Yes | 5 | 1 | 4 / 3 | Battery and charger constraints |
| `HandCart` | Yes | 3 | 4 | 2 / 2 | Small batch collection |
| `TuggerTrain` | Yes | 6 | 6 | 5 / 5 | Shared origin, multiple destinations in first-request order |
| `AGV` | No | 6 | 1 | 0 / 0 | Guided transport with battery and traffic |
| `AMR` | No | 6 | 1 | 0 / 0 | Checks the other Manhattan turn when the first is occupied |
| `OverheadCrane` | Yes by default | 3 | 1 | 15 / 15 | Sequential bridge and trolley motion above floor traffic |
| `RobotArm` | No | 6 | 1 | 1 / 1 | Gripper travels straight between stations within reach of the base |
| `RailGuidedVehicle` | Optional | 6 | 1 | 0 / 0 | Powered straight rail along the x or y axis |

```python
from manufacturing_sim_s import TuggerTrain, Worker

train = TuggerTrain("Train", (6, 8), capacity=4, dwell_time=5)
driver = Worker("Sam", (4, 8), skills=["transport"])
for cell in (left_rack, right_rack):
    plant.connect(dock, cell, transporter=train, worker=driver)
```

- Set `capacity`, `speed`, `load_time` and `unload_time` to measured values. Capacity counts parts. `dwell_time` defaults to zero except for the tugger (20 seconds). Simultaneous requests can share a trip. An initially partial load waits the specified collection window. A vehicle collects for one destination unless it supports multiple stops. A tugger returns when the next pickup requires it.
- For fleet batching use a `ResourcePool` with matching class, capacity and dwell time. Mixed pools dispatch one request per trip. Parts must satisfy downstream reservation rules before joining a load.
- The AMR uses the plant path model. With `distance_method="manhattan"` it can choose between two equal-length paths before departure. If both are occupied it waits. It does not continuously replan. AGVs, AMRs and electric pallet trucks share the charging policy under `Operations`.
- The crane includes hoisting in handling time. The robot base is the center of its initial footprint and `reach` defaults to 10 ft. The rail passes through its initial center and defaults to `axis="x"`. Stops are checked at station centers. The arm and crane ignore floor traffic. These are 2D timing models without load weight, articulation or swept-volume collision checks.
- Inspect `run.transporter_metrics` for physical trips, handling time, loaded and empty travel, charging, traffic and reservation utilization. Each trip can contain several part movements. Handling is included in part transport time and excluded from vehicle travel time.

## Add a fixed route stage

Place fixed equipment **in** the product route. Use `direct=True` at adjacent interfaces or assign a carrier for the gap.

| Class | Defaults and behavior |
|---|---|
| `ASRS` | Finite buffer with 24 slots. One shared shuttle takes 12 s to store and 10 s to retrieve. Set `store_time` and `retrieve_time` for measured cycles. Retrieval starts when downstream routing and reservations permit. |
| `Conveyor` | 2 ft/s, accumulating, unlimited capacity. Transit time is length divided by speed. Length defaults to the longer footprint dimension. |
| `GravityRoller` | Accumulating rollers at an effective average 1.5 ft/s. |
| `Chute` | Single-place non-accumulating slide at an effective average 6 ft/s. |
| `VerticalLift` | One place, 12 ft rise and 3 ft/s. The empty platform returns before the next load. |

```python
from manufacturing_sim_s import Conveyor, FailureProfile

belt = Conveyor("Transfer", (25, 12), 20, 4, capacity=4, speed=2,
                accumulating=False, failure_profile=FailureProfile(mtbf=600, mttr=30))
```

When a downstream buffer is full, an accumulating belt lets following loads advance to discharge within its capacity. A non-accumulating belt pauses following loads while the outlet waits for space. The model tracks transit and slots, without individual roller spacing. All moving loads share one failure clock and repair. Python accepts busy-time or calendar-time profiles and an optional registered repair worker. Enable `event_log=True` for repair, store, retrieve, load and unload events.

## Desktop, AI and extensions

In **Create plant manually**, select **components** and choose the equipment type. The table shows fields for the types present. Enter dimensions, reach, travel length, speed and times in the selected plant units. Omitted defaults use the physical values above. For conveyor failures enter both MTBF and MTTR in the selected time unit. The editor uses fixed busy-time intervals.

Enter worker skills as comma-separated names. Choose the operating mode in **components** and reference workers by ID in the operator, loading worker and unloading worker columns. When an operator is already assigned on the equipment, use only the equipment ID in **connections**. Otherwise enter `train+driver` for a staffed carrier, `robot` for an autonomous one or `direct` for an adjacent transfer. Use component IDs. AI and MCP drafts accept the same types and fields. Review inferred values before approving the run.

For a local [add-on](addons.md), ask the assistant to add three seconds per tote to loading for the feeder and test both loading and unloading. The `handling` hook receives total default seconds as `base`, part count as `count`, simulation time as `now` and a numeric `loading` flag. A suitable expression is `base + 3 * count if loading else base`.

Python models can also specialize a carrier without modifying the engine.

```python
from manufacturing_sim_s import HandCart

class LoadedCart(HandCart):
    def travel_seconds(self, distance, loaded):
        speed = self.speed * (0.75 if loaded else 1)
        return distance / speed
```

Use a subclass of a staffed carrier or an autonomous carrier to inherit the corresponding dispatch behavior. Custom subclasses stay in Python. Saved JSON accepts built-in equipment and project exports retain approved local rules.
