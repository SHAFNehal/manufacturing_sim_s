"""Project-scoped rules. Interpret numeric expressions without importing plugins."""
from __future__ import annotations

import ast
import hashlib
import io
import json
import math
import operator
import zipfile
from pathlib import Path

from .providers import HOME, identifier, save_json

LIBRARY = HOME / "addons"
HOOKS = {
    "handling": ("base", "count", "loading", "now"),
    "processing": ("base", "cycles", "now", "slot", "changed", "random"),
    "maintenance": ("cycles", "now", "slot", "changed", "random"),
    "queue": ("priority", "arrival", "now", "duration"),
    "routing": ("released", "routes", "now", "random"),
    "metric": ("units", "elapsed", "lead", "wip", "travel"),
    "report": ("units", "elapsed", "lead", "wip", "travel"),
}
OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
       ast.Div: operator.truediv, ast.Mod: operator.mod, ast.FloorDiv: operator.floordiv,
       ast.Eq: operator.eq, ast.NotEq: operator.ne, ast.Lt: operator.lt, ast.Gt: operator.gt,
       ast.LtE: operator.le, ast.GtE: operator.ge}


def number(value):
    if type(value) not in (float, int) or not -1e15 <= value <= 1e15:
        raise ValueError("Rule must use finite numbers of magnitude up to 10^15.")
    return float(value)


def expression(node, fields):
    """Compile only an allowlist of arithmetic nodes to local operations."""
    if isinstance(node, ast.Constant):
        value = number(node.value)
        return lambda ctx: value
    if isinstance(node, ast.Name) and node.id in fields:
        return lambda ctx: number(ctx[node.id])
    if isinstance(node, ast.IfExp):
        test, yes, no = (expression(n, fields) for n in (node.test, node.body, node.orelse))
        return lambda ctx: yes(ctx) if test(ctx) else no(ctx)
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        inner = expression(node.operand, fields)
        return lambda ctx: -inner(ctx)
    if isinstance(node, ast.Compare) and len(node.ops) == 1:
        left, op, right = node.left, node.ops[0], node.comparators[0]
    elif isinstance(node, ast.BinOp):
        left, op, right = node.left, node.op, node.right
    else:
        raise ValueError("Only numeric arithmetic, comparisons and conditional expressions are supported.")
    if type(op) not in OPS:
        raise ValueError("Unsupported operator.")
    a, b = expression(left, fields), expression(right, fields)
    return lambda ctx: OPS[type(op)](a(ctx), b(ctx))


def digest(spec):
    return hashlib.sha256(json.dumps(spec, sort_keys=True, allow_nan=False).encode()).hexdigest()


def validate(spec):
    if not isinstance(spec, dict) or not {"name", "version", "hook", "target", "expression", "tests", "description"} <= spec.keys():
        raise ValueError("Incomplete add-on manifest.")
    identifier(spec["name"])
    identifier(spec["target"])
    if spec["version"] != 1 or spec["hook"] not in HOOKS or len(json.dumps(spec)) > 32000:
        raise ValueError("Unsupported extension API, hook or manifest size.")
    if spec.keys() - {"name", "version", "hook", "target", "expression", "tests", "description", "parameters", "worker"}:
        raise ValueError("Unknown extension fields.")
    if spec.get("worker"):
        identifier(spec["worker"])
        if spec["hook"] != "maintenance":
            raise ValueError("Worker reservation is only available during maintenance.")
    fields = HOOKS[spec["hook"]]
    params = spec.get("parameters", {})
    for key, value in params.items():
        if identifier(key) in fields:
            raise ValueError("Parameter shadows an input.")
        number(value)
    source = spec["expression"]
    if not isinstance(source, str) or len(source) > 500 or "\n" in source:
        raise ValueError("Supply a single expression of up to 500 characters.")
    try:
        tree = ast.parse(source, mode="eval")
    except SyntaxError:
        raise ValueError("Invalid expression.") from None
    if len(list(ast.walk(tree))) > 100:
        raise ValueError("Rule exceeds the operation limit.")
    evaluate = expression(tree.body, set(fields) | params.keys())
    if not isinstance(spec["tests"], list) or not 1 <= len(spec["tests"]) <= 20:
        raise ValueError("Provide 1–20 numeric test cases.")

    def rule(**context):
        try:
            value = number(evaluate({**params, **context}))
        except (KeyError, ArithmeticError) as exc:
            raise ValueError(f"Invalid rule inputs for {spec['name']}: {exc}") from None
        if spec["hook"] in ("processing", "maintenance", "handling") and value < 0:
            raise ValueError("Duration must be nonnegative.")
        if spec["hook"] == "routing" and (not value.is_integer() or not 0 <= value < context["routes"]):
            raise ValueError("Invalid product route index.")
        return value
    return rule


def verify(spec):
    rule = validate(spec)
    for test in spec["tests"]:
        if set(test["inputs"]) - set(HOOKS[spec["hook"]]):
            raise ValueError("Test uses unknown inputs.")
        actual = rule(**test["inputs"])
        if not math.isclose(actual, number(test["expected"]), abs_tol=1e-9):
            raise ValueError(f"Test failed. Expected {test['expected']}, received {actual}.")
    return rule


def generate(ai, project, request):
    prompt = """Prefer built-in options or an existing rule. If already supported, missing details or beyond
the hooks, return {"advice":"explain or ask a question"}. Otherwise return a single JSON object
{"name":"cleaning","version":1,"target":"mill","description":"Clean every fifth cycle",
"hook":"maintenance","parameters":{"interval":5},"expression":"900 if cycles % interval == 0 else 0",
"tests":[{"inputs":{"cycles":5},"expected":900},{"inputs":{"cycles":4},"expected":0}]}.
Use existing component IDs. Optional worker ID only for maintenance. Use target plant for metric/report.
Handling targets a vehicle and returns nonnegative seconds for a pickup (loading=1) or drop-off
(loading=0). Count is the parts handled at this stop and base is the total default seconds.
Processing returns seconds replacing base before labor. Maintenance returns seconds AFTER each completed
slot cycle. changed is 1 on product changes. Queue returns priority, lowest first. Routing returns
a zero-based index among the source's product routes. Use arithmetic, simple comparisons, ternaries,
no calls, loops, attributes, imports, power or boolean operators. Numeric inputs by hook: """
    prompt += json.dumps(HOOKS) + "\nAvailable: " + json.dumps(inventory(project))
    prompt += "\nDraft: " + json.dumps(project.draft.to_dict()) + "\nRequest: " + request

    def check(spec):
        if isinstance(spec, dict) and isinstance(spec.get("advice"), str):
            return {"advice": spec["advice"]}
        validate(spec)
        return spec
    return ai.generate(prompt, check)


def source(spec):
    return "def rule(" + ", ".join((*HOOKS[spec["hook"]], *spec.get("parameters", {}))) + "):\n    return " + spec["expression"] + "\n"


def write(root, spec):
    validate(spec)
    path = root / identifier(spec["name"])
    if path.is_symlink():
        raise ValueError("Linked extensions are unsupported.")
    if (path / "addon.json").exists() and digest(read(root, spec["name"])) != digest(spec):
        raise ValueError("Use a new add-on name to preserve the existing version.")
    save_json(path / "addon.json", spec)
    (path / "extension.py").write_text(source(spec), encoding="utf8")
    (path / "README.md").write_text(str(spec["description"]), encoding="utf8")


def read(root, name):
    folder = root / identifier(name)
    try:
        spec = json.loads((folder / "addon.json").read_text(encoding="utf8"))
        validate(spec)
        if spec["name"] != name or (folder / "extension.py").read_text(encoding="utf8") != source(spec):
            raise ValueError("Source differs from its manifest. Restore or re-import the reviewed version.")
        return spec
    except FileNotFoundError:
        raise ValueError(f"Missing add-on {name}. Restore the project copy.") from None


def pins(root):
    path = root / "addons.lock"
    return json.loads(path.read_text()) if path.exists() else {}


def inventory(project):
    local = project.root / "addons"
    return {"project": [p.parent.name for p in local.glob("*/addon.json")],
            "personal": [p.parent.name for p in LIBRARY.glob("*/addon.json")],
            "enabled": pins(project.root)}


def trust_path(project, name):
    return project.root / ".trusted" / identifier(name)


def manage(project, action, name="", spec=None, approved_hash=None):
    root = project.root / "addons"
    lock = pins(project.root)
    if action == "list":
        return inventory(project)
    if action == "create":
        write(root, spec)
        name = spec["name"]
    identifier(name)
    if action == "disable":
        lock.pop(name, None)
        save_json(project.root / "addons.lock", lock)
        return inventory(project)
    if action == "remove":
        if name in lock:
            raise ValueError("Disable this rule before removing it.")
        for filename in ("addon.json", "extension.py", "README.md"):
            (root / name / filename).unlink(missing_ok=True)
        trust_path(project, name).unlink(missing_ok=True)
        return inventory(project)
    if action == "copy":
        write(root, read(LIBRARY, name))
    item = read(root, name)
    value = digest(item)
    trust = trust_path(project, name)
    if action == "enable":
        if approved_hash != value:
            raise ValueError("Review and trust the exact source before enabling.")
        verify(item)
        trust.parent.mkdir(exist_ok=True)
        trust.write_text(value)
        lock[name] = value
        save_json(project.root / "addons.lock", lock)
    if action == "install":
        if not trust.exists() or trust.read_text() != value:
            raise ValueError("Approve and test the local version first.")
        write(LIBRARY, item)
    if action == "test":
        if approved_hash != value:
            raise ValueError("Review the source first.")
        verify(item)
    return {"spec": item, "source": source(item), "hash": value, "enabled": lock.get(name) == value}


def package(project, name):
    item = read(project.root / "addons", name)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as archive:
        archive.writestr("addon.json", json.dumps(item, indent=2))
        archive.writestr("extension.py", source(item))
    return buf.getvalue()


def unpack(project, data):
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        if archive.getinfo("addon.json").file_size > 32000:
            raise ValueError("Manifest too large.")
        return manage(project, "create", spec=json.loads(archive.read("addon.json")))


def attach(project, plant):
    hooks = {}
    components = {cid: item.get("name", cid) for cid, item in project.draft.to_dict()["components"].items()}
    from ..components import Carrier, Machine, Worker, Source
    objects = {c.name: c for c in plant.components}
    for name, value in pins(project.root).items():
        spec = read(project.root / "addons", name)
        trust = trust_path(project, name)
        if digest(spec) != value or not trust.exists() or trust.read_text() != value:
            raise ValueError(f"Review {name} again. Missing trust or changed rule.")
        hook = spec["hook"]
        if hook in ("metric", "report"):
            hooks[hook, name] = verify(spec)
            continue
        target = objects.get(components.get(spec["target"]))
        expected = {"routing": Source, "handling": Carrier}.get(hook, Machine)
        if not isinstance(target, expected) or (hook, target) in hooks:
            raise ValueError(f"Check the target or duplicate {hook} rule for {name}.")
        if hook == "routing" and plant.production_plan:
            plan = plant.production_plan
            if target.name in plan.controlled or target.name in plan.schedules:
                raise ValueError("Routing rules cannot override explicit production orders or schedules.")
        if spec.get("worker"):
            worker = objects.get(components.get(spec["worker"]))
            if not isinstance(worker, Worker):
                raise ValueError("Missing maintenance worker.")
            hooks["technician", target] = worker
        hooks[hook, target] = verify(spec)
    plant.extension_hooks = hooks
    return plant
