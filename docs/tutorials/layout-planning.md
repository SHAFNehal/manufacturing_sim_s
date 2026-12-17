# Plan Coordinates and Clearance

A reliable layout starts as a footprint table. Do not treat positions as component centers: `position=(x, y)` is always the bottom-left corner.

## Convert a floor plan to coordinates

For a component at `(x, y)` with width `w` and depth `d`, its occupied ranges are `x` through `x + w` and `y` through `y + d`.

| Component | Position | Size | Occupied x-range | Occupied y-range |
|---|---:|---:|---:|---:|
| Receiving | `(7, 44)` | 10 × 10 | 7–17 | 44–54 |
| Cutting | `(44, 44)` | 12 × 10 | 44–56 | 44–54 |
| WIP Buffer | `(81, 25)` | 10 × 14 | 81–91 | 25–39 |
| Assembly | `(44, 10)` | 12 × 10 | 44–56 | 10–20 |
| Shipping | `(7, 10)` | 10 × 10 | 7–17 | 10–20 |

The two docks share the west wall of the 100 × 64 ft plant. Cutting and Assembly share an x-range, with 24 ft of open floor between them. The buffer on the east side completes the U.

## Choose the distance model

```python
plant = Plant("Aisle Layout", 100, 64, distance_method="manhattan")
```

- `"manhattan"` adds horizontal and vertical travel and suits orthogonal aisles.
- `"euclidean"` uses straight-line distance and suits unrestricted open-floor movement.

Distance is measured center to center. Check a proposed move without running:

```python
print(plant.distance(receiving, cutting))
```

## Let validation check the geometry

```python
try:
    plant.validate()
except Exception as error:
    print(error)
```

Validation checks every component against the plant boundary. It checks clearance between stationary Sources, Machines, Buffers, and Sinks using their rectangular edges; mobile resources do not reserve permanent floor clearance.

When a message says `Assembly is 2.00 ft from WIP Buffer`, move either footprint until the reported gap is at least `plant.clearance`. Moving only the visual label has no effect—the position and dimensions define the geometry.

## Move a component safely

Use a scenario copy to preserve the baseline:

```python
candidate = plant.copy()
candidate.name = "Candidate Layout"
candidate.move(cutting, (34, 44))
print(candidate.validate())
```

`candidate.move(...)` accepts the original component and finds its same-name, same-type copy. Validate after all related moves; an intermediate coordinate may temporarily conflict with a component that you plan to move next.

## Layout planning rules

- Reserve clearance around full footprints, not just center points.
- Keep realistic width and depth values; undersized rectangles hide conflicts.
- Leave extra space where queues, people, or maintenance access are expected.
- Use unique, descriptive component names because reports and saved configurations use them.
- Visualize before simulation and compare the arrows with the intended process chart.

Next, assign movement resources in [Routes and Material Handling](routing-and-transport.md).
