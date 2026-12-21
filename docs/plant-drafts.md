# Review a plant draft

A sketch may show where a mill sits and leave its processing time unknown. Save the work as a draft, ask for the missing information and inspect the layout before building a runnable plant.

This experimental Python example uses prepared data and scripted answers. It works offline after installation. See the [desktop and provider guide](assistant.md) for drawing recognition and live model connections.

## Run the worked example

From a checkout of the repository, run the [machining example](examples/plant_draft.py).

```sh
uv run --extra ai python examples/plant_draft.py
```

In **outputs/animations**, open **layout.png** to inspect the reconstructed layout, **machining.html** to watch the replay and **machining_report.html** to inspect performance. **draft.json** preserves the editable draft. **plant.json** is the approved simulator configuration.

The AGV brings one bracket every minute. The mill takes 45 seconds on its first cycle. Each completed cycle adds 1% of the original processing time to the next cycle on that slot. With ten brackets, the last cycle takes 49.05 seconds and the mean is 47.025 seconds. The simulation drains the remaining work after the ten-minute arrival cutoff.

## Review your own changes

From the repository root, start `uv run --extra ai python`. The prepared model is included in the package.

```python
from manufacturing_sim_s.ai.sample import machining_draft

draft = machining_draft()
print(draft.review().questions)
draft.update("components.mill.processing_time", 0.75)
draft.update("components.mill.position", [11, 4], source="confirmed")
draft.update("components.mill.capacity", 1)
draft.save("review.json")

review = draft.review()
for issue in review.issues:
    print(issue.level, issue.path, issue.message)

if review.ready:
    figure, axes = draft.preview()
    figure.savefig("review.png")
```

Inspect the drawing and assumptions before approving. A blocking issue prevents compilation. Confirmations identify estimates and defaults for review. Informational items explain standard settings. The questions list contains up to four prompts, with blockers first.

```python
draft.approve()
plant = draft.build()
result = plant.run(duration=600, seed=42)
print(result.headline_metrics)
```

Approval applies to the current revision. Editing a field or reopening with `PlantDraft.load("review.json")` requires a fresh approval. To try a clearance conflict, set the mill position to `[2, 4]` and call `draft.review()`.

## Draft format

For [equipment staffing](material-handling.md#assign-an-operator-and-handlers), supply Worker IDs in `operator`, `loading_worker` or `unloading_worker`. Worker `skills` accepts comma-separated names. New cranes default to `manual`. When the operator is assigned on a carrier, use its ID alone on the connection.

Use `from manufacturing_sim_s.ai import PlantDraft, draft_schema`. Call `draft_schema()` for the JSON Schema. Unknown fields are rejected. Omit missing measurements or clear a field with `draft.update(path, None)`.

- Use `draft_version` 2 for [production planning](production-planning.md). Version 1 remains readable. The plant needs a name, width and height.
- Use `ft` or `m` for length and `s` or `min` for time. Speeds use the selected length per time unit. Explicit measurements convert to feet and seconds. Omitted settings retain simulator defaults, including six feet of clearance, Manhattan distance and the standard mobile resource sizes.
- Key components by stable IDs such as `mill`. Optional display names can change without rewriting routes. Component positions are lower-left coordinates.
- Drafts support sources, [production machine profiles](machines.md), combiners, separators, conveyors, buffers, sinks, workers, [carriers and fixed handling equipment](material-handling.md) and mobile resource pools. Routes begin at a source, combiner or named-output separator and end at a combiner, named-output separator or sink. Connections use keys such as `input>mill` and values naming a worker, autonomous carrier, vehicle+driver pair or pool, or `direct` for a zero-time handoff.
- Track evidence by field path in `provenance` or pass `source=` to `update`. Supported values are `observed`, `inferred`, `default`, `supplied` and `confirmed`.
- Optional `plant.daily_hours` sets the daily machine window in hours. `plant.conwip_limit` caps released work in progress. A machine can specify `queue_discipline`, including FIFO, LIFO, SPT, EDD or PRIORITY.
- For advanced equipment, distributions and branching routes, continue using the existing Python plant API.

## Processing-time extensions

Use `draft.update("components.mill.tool_wear_rate", 0.01)` or pass `processing_rule=ToolWear(0.01)` to a Python machine. Import `ToolWear` from `manufacturing_sim_s.extensions`. Production plans, combiners, conveyors and pools use schema 4. Other configurations containing this rule or a plant shift calendar use schema version 3. Ordinary configurations continue to use version 2.

For a trusted custom Python rule, implement `processing_time(self, cycle)` on a copyable object. The engine creates one copy per machine slot per run. The immutable cycle describes the machine, product, slot, number of completed cycles, sampled base time and simulation clock. Return finite nonnegative seconds before collaborative worker adjustment. A batch counts as one cycle.

Only the built-in tool wear rule currently round-trips through JSON. Saving an arbitrary Python rule raises a configuration error. The draft loader never imports user code.
