# Example Gallery

Each script is intentionally smaller than a course lab and runs independently after `uv sync`:

```powershell
uv run python examples/single_machine.py
```

Examples write only when an export call is shown. They use short scheduled windows so they are suitable for exploration.

## Production decisions

Run `uv run python examples/operations_study.py` to compare two oven batch sizes. Under `outputs/animations/`, open `operations.html` for the replay, `comparison.html` for five matched runs and `report.html` for the assessment. The [operations guide](../docs/operations-study.md) explains the defaults. Labs 13–15 embed this factory and use a different seed.
