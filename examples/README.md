# Example Gallery

Run each script independently from the repository root after `uv sync`.

```powershell
uv run python examples/single_machine.py
```

## Production machines and stock

| Run from the repository root | What to check |
| --- | --- |
| `uv run python examples/operator_tending.py` | [Trace two brackets](../docs/tutorials/machine-tending.md). Compare the last shipment when an operator stays, leaves or shares one jig. |
| `uv run python examples/machine_tending.py` | [Compare CNC staffing](../docs/machines.md) with tool replacement, service, inspection and packing in `outputs/animations/machine_tending/comparison.html`. |
| `uv run python examples/warehouse.py` | [Reconcile stock](../docs/inventory.md) after a short delivery, a count and four transfers. |
| `uv run python examples/roller_orders.py` | [Follow two assembly levels](../docs/production-planning.md) and check how a delayed seal delivery affects on-time shipments. |

## Conveyor roller factory

Run `uv run python examples/roller_factory.py` from this checkout. The example uses the buffered assembly fix in this source tree. Times are seconds and positions are in feet. The plant and its costs are illustrative.

A machinist shares a saw and a lathe. A fitter deburrs shafts, an inspector gauges bearings, and an assembler press-fits one tube, one shaft and two bearings. A spin test rejects defective rollers. A packer prepares shipments. The forklift driver serves receiving and shipping, while two automated tugs share a charger and carry work between stations.

The eight-hour release window starts a kit every five minutes when materials are available. After cutoff the plant finishes work it can complete. Both policies order 24 bearings with a 20-minute delivery time. The reorder trigger includes two pieces of safety stock. Change `POLICIES` to try different reorder points.

| Seed 42 | Late (trigger 2) | Early (trigger 12) |
| --- | ---: | ---: |
| Bearing stockouts | 6 | 0 |
| Rollers assembled | 84 | 96 |
| Rejected at test | 4 | 5 |
| Shipped by cutoff | 78 | 88 |
| Total shipped after draining | 80 | 91 |
| Unassembled components | 24 | 0 |

Open `outputs/animations/roller_factory/comparison.html` for synchronized replays. Each policy also has a standalone replay and report. The reports use a blended material cost per issued component. Roller lead time starts when its kit forms at the press.

Inspect `outputs/plots/roller_factory_inventory.png` and the CSV files under `outputs/csv/roller_factory/{late,early}/`. Each material balance checks that opening stock plus deliveries equals issues plus closing stock. Issued inputs either enter a roller or remain unfinished. The late policy leaves 12 tubes and 12 shafts at the press. Open purchase orders do not count as receipts. Test more seeds before drawing conclusions about a policy.

## Explore factory layouts

Run `examples/custom_layout.py` for a U-shaped line with both docks on the west side, or `examples/smart_factory_v1.py` for parallel assembly cells served by a shared fleet. Open `assembly.html` or `smart_factory_v1.html` under `outputs/animations/`.

## Production decisions

Run `uv run python examples/operations_study.py` to compare two oven batch sizes. Under `outputs/animations/`, open `operations.html` for the replay, `comparison.html` for five matched runs and `report.html` for the assessment. The [operations guide](../docs/operations-study.md) explains the defaults. Labs 13–15 embed this factory and use a different seed.
