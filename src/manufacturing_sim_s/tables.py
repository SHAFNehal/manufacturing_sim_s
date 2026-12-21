"""Shared record and UTF-8 CSV adapters for planning tables."""
import csv
import json
from dataclasses import asdict, fields
from pathlib import Path

from .planning import (TABLES, Arrival, ArrivalSchedule, Invalid, ProductionPlan, RateSchedule,
                       RateWindow, check)


def columns(cls):
    return {f.name: f.type for f in fields(cls)}


COLUMNS = {key: columns(cls) for key, cls in TABLES.items()}
COLUMNS.update(bom=dict(parent="str", component="str", quantity="int"),
               schedules=dict(source="str", kind="str", repeat="float", delay="float",
                              max_events="int", max_units="int"),
               arrivals=dict(source="str", **columns(Arrival)),
               rates=dict(source="str", **columns(RateWindow)))


EDITOR_COLUMNS = dict(COLUMNS, products=dict(id="str", route="str"),
                      connections=dict(edge="str", handler="str"))


def parse(table, row, number):
    result = {}
    for key, val in row.items():
        try:
            kind = EDITOR_COLUMNS[table][key]
            if val == "" or val is None:
                continue
            if kind == "dict":
                val = json.loads(val) if isinstance(val, str) else val
            elif isinstance(val, str):
                val = {"int": int, "float": float, "str": str}[kind](val)
            result[key] = val
        except (KeyError, TypeError, ValueError) as exc:
            raise Invalid(f"{table}.csv row {number}, field {key}: {exc}") from exc
    return result


def from_records(records):
    tables = {key: [] for key in TABLES}
    bom = {}
    schedules = {}
    for table in sorted(records, key=lambda k: k != "schedules"):
        if table not in COLUMNS:
            raise Invalid(f"Unknown table {table}")
        for i, raw in enumerate(records[table], 2):
            try:
                row = parse(table, raw, i)
                if table == "bom":
                    recipe = bom.setdefault(row["parent"], {})
                    if row["component"] in recipe:
                        raise Invalid("Duplicate component")
                    recipe[row["component"]] = row["quantity"]
                elif table == "schedules":
                    name = row.pop("source")
                    if name in schedules:
                        raise Invalid("Duplicate schedule")
                    schedules[name] = dict(row, rows=[])
                elif table in ("arrivals", "rates"):
                    name = row.pop("source")
                    kind = RateSchedule if table == "rates" else ArrivalSchedule
                    schedule = schedules.setdefault(name, dict(kind=kind.__name__, rows=[]))
                    if schedule["kind"] != kind.__name__:
                        raise Invalid("Mixed arrival strategies")
                    check((RateWindow if table == "rates" else Arrival)(**row))
                    schedule["rows"].append(row)
                else:
                    check(TABLES[table](**row))
                    tables[table].append(row)
            except (KeyError, TypeError, Invalid) as exc:
                raise Invalid(f"{table}.csv row {i}: {exc}") from exc
    return ProductionPlan(**tables, bom=bom, schedules=schedules)


def to_records(plan):
    records = {table: [asdict(r) for r in getattr(plan, table)] for table in TABLES}
    records.update(arrivals=[], rates=[], schedules=[], bom=[
        dict(parent=p, component=c, quantity=q)
        for p, recipe in plan.bom.items() for c, q in recipe.items()])
    for name, spec in plan.to_dict()["schedules"].items():
        key = "rates" if spec["kind"] == "RateSchedule" else "arrivals"
        records[key].extend(dict(source=name, **row) for row in spec.pop("rows"))
        records["schedules"].append(dict(source=name, **spec))
    return records


def read_table(key, stream):
    reader = csv.DictReader(stream)
    header = reader.fieldnames or []
    if not header or len(set(header)) != len(header) or set(header) - EDITOR_COLUMNS[key].keys():
        raise Invalid(f"Check headers in {key}.csv.")
    return [parse(key, row, i) for i, row in enumerate(reader, 2)]


def from_csv(folder):
    records = {}
    for table in COLUMNS:
        path = Path(folder) / f"{table}.csv"
        if path.exists():
            with path.open(encoding="utf-8-sig", newline="") as stream:
                records[table] = read_table(table, stream)
    if not records:
        raise Invalid("No production tables found.")
    return from_records(records)


def write_table(key, rows, stream):
    writer = csv.DictWriter(stream, EDITOR_COLUMNS[key])
    writer.writeheader()
    for row in rows:
        writer.writerow({k: json.dumps(v, ensure_ascii=False) if isinstance(v, dict) else v
                         for k, v in row.items()})


def to_csv(plan, folder):
    path = Path(folder)
    path.mkdir(parents=True, exist_ok=True)
    for key, rows in to_records(plan).items():
        with (path / f"{key}.csv").open("w", encoding="utf-8", newline="") as stream:
            write_table(key, rows, stream)
    return path
