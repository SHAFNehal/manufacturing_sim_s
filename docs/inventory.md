# Inventory and warehousing

Can the mill ship four blanks if the supplier delivers only three of the four units on its purchase order? Run the [warehouse example](examples/warehouse.py) from the repository root.

```bash
uv run python examples/warehouse.py
```

The script saves and reloads the plant, runs 120 seconds with seed 42 and writes **outputs/animations/warehouse/**. Open **replay.html** to follow Lee and the forklift. Use **report.html** and the **results/** CSV files to check the following events.

| Time in seconds | What to check |
| --- | --- |
| 0–5 | Two blanks start in Stores. One goes into quarantine. Two short-life blanks arrive against a confirmed receipt. |
| 10 | The first transfer selects both short-life blanks. Lee picks them from the AS/RS and drives them to Feed. |
| 25–35 | The hold clears. The second transfer reserves both opening units, triggering a purchase of four. |
| 55–65 | The purchase is due at 55. Three arrive at 65. |
| 100 | A physical count finds two in Stores. The ledger records one loss. |

**Four blanks ship.** The initial stock and confirmed receipt cover all four releases. Stores closes with two blanks worth $10, and Line closes empty. The supplier filled five of six units across two deliveries. One delivery was on time and complete, so OTIF is 50%.

Try changing the rotation from `fefo` to `fifo`. Check the lot names in the transfers CSV. Then increase the picking time and compare the arrival times and worker utilization.

## Configure storage and supply

In the desktop plant editor, use the production plan tables. The example's **inputs/** folder contains CSVs with the same headers. In Python, pass the rows to [ProductionPlan](production-planning.md). An assistant can also prepare these rows in a plant draft. Review the location order, equipment connections and supplier assumptions before running.

- **inventory** accepts one `StockItem` per SKU and location. Production reserves from the first row for each SKU. Additional locations need explicit transfers. A source SKU without an account has unlimited supply. Keep legacy source `Stock` separate from production plans.
- **storage** optionally names a Buffer or ASRS. Opening stock and receipts occupy physical slots. A delivery waits for room for the entire lot. Split lots larger than the store. Assign a qualified worker as `picker` with a positive `pick_time` in seconds to include picking labor. By default there is no manual pick delay.
- **transfers** uses location names. Connect the two distinct storage components in the direction of travel and assign handling equipment and any required driver. At the scheduled time, enough free units must exist at origin. Each unit reserves destination space before retrieval and travels through the handling model. A blank lot filter allows the rotation rule to choose. There is no automatic search across other locations.
- **receipts** uses absolute arrival seconds. Omit location to use the first account. Scheduled receipts precede simultaneous demand. Choose `supply="confirmed"` to count a receipt toward on-order stock from the start. The default `independent` supply only affects stock when received. Set `promised` for a different due time.
- **suppliers** sets automatic purchase performance. A positive `lot_size` enables purchases when available plus on-order minus waiting demand reaches or falls below reorder point plus safety stock. Safety stock remains usable. Lead time is fixed or uniform up to `lead_time_max`. Reliability defaults to 1. A late purchase adds `delay` seconds. Delivered units equal the ordered quantity times `fill_rate` rounded up. The default fraction is 1. Scheduled receipts use their explicit times and quantities.

## Control lots and reservations

FIFO issues the oldest available receipt first. FEFO selects the earliest expiry, putting undated stock last. Set absolute `expires` seconds on opening stock or receipts, or a relative `shelf_life` for automatic purchases. Zero means no expiry. Expired units leave the store, including held stock. A reservation that expires before release needs fresh material.

Use **stock_actions** for scheduled interventions. Include the SKU and optionally the location and lot for stock adjustments.

| Action | Effect |
| --- | --- |
| `count` | Set the physical total to the counted quantity. Reductions can only remove free units. |
| `quarantine` | Hold free units in place. |
| `clear` | Release held units for use. |
| `discard` | Remove held units from stores. |
| `cancel` | Supply an order name instead of a SKU. Release unissued reservations and return staged siblings. Final work already in process can finish. |

For quarantine, clear and discard, quantity zero selects all eligible units. A count of zero means the bin or selected lot is empty.

Use at most one **inventory_policy** row. The default `dispatch="ready"` lets stocked arrivals pass a waiting SKU at a shared source. Choose `fifo` for strict sequence and inspect `blocked_by` in the input log. Ready orders retain priority and due-date sequencing.

When a kit fails inspection, the default `rejected_kit="hold"` keeps staged siblings in WIP and can stall a capped line. Choose `return`, `quarantine` or `scrap` to free WIP. Returns to a full store remain held. Material without an account goes to a separate Recovery location. Review dispositions and order shortfalls before scheduling replacements. The simulator creates no automatic replacement orders for rejects.

## Check the ledger

[Machine consumables](machines.md) can have stock accounts without separate product routes. Look for consumed units in the stock balance and the supply phase in the machine log.

Use `run.stock_balance` by SKU and location. Closing stock equals available plus reserved plus quarantined. Stockout seconds measure sustained zero availability, even without demand. Inspect waiting requests separately. Check `run.stock_transfers` for units awaiting space or in transit and `run.deliveries` for purchase commitments, arrival and putaway times. Supplier metrics use deliveries due before the reporting cutoff.

`run.material_balance.difference` should be zero for every SKU. Order history and material reconciliation include warm-up. Observed holding hours and operating costs exclude warm-up. Purchases due at or beyond cutoff stay outstanding. Work already admitted can drain after cutoff. Use the genealogy export for the stock location and lot of issued parts.
