"""Local stdio interface. The connected client controls its own data sharing."""
from mcp.server.fastmcp import FastMCP

from .draft import PlantDraft
from .project import Project, workspace
from .schema import draft_schema

server = FastMCP("Manufacturing Simulator (Small)")


@server.tool()
def get_capabilities() -> dict:
    """Discover supported components and units."""
    schema = draft_schema()["properties"]
    return {"components": schema["components"]["additionalProperties"]["properties"]["type"]["enum"],
            "production": list(schema["production"]["properties"]),
            "draft_versions": [1, 2], "units": schema["units"], "review": "Use the returned revision after user confirmation."}


@server.tool()
def get_plant_schema() -> dict:
    """Get the complete draft specification."""
    return draft_schema()


@server.tool()
def create_draft(name: str, draft: dict) -> dict:
    """Create a new project without replacing another project."""
    project = Project(PlantDraft(draft), name)
    project.root.mkdir(parents=True, exist_ok=False)
    return project.save().inspect()


@server.tool()
def update_draft(name: str, changes: dict) -> dict:
    """Apply dotted field changes. Replace a whole table with e.g. production.orders."""
    return Project.open(name).edit(changes, source="inferred").inspect()


@server.tool()
def review_draft(name: str) -> dict:
    """Return review questions and issues."""
    return Project.open(name).inspect()


@server.tool()
def validate_plant(name: str) -> dict:
    """Check draft structure, geometry, assignments and routes."""
    return review_draft(name)


@server.tool()
def preview_layout(name: str) -> str:
    """Draw a preview for local review."""
    return str(Project.open(name).preview())


@server.tool()
def run_simulation(name: str, approved_revision: str, duration: float = 28800,
                   seed: int = 42, replications: int = 1, analyst_profile: str | None = None) -> dict:
    """Confirm revision and settings. Only set analyst_profile with explicit consent to send
    run metrics, costs and equipment names to that saved model profile for interpretation.
    """
    project = Project.open(name)
    project.approve(approved_revision)
    project.run(duration, seed, replications=replications, analyst=analyst_profile)
    return get_results(name)


@server.tool()
def get_results(name: str) -> dict:
    """Get the latest completed simulation."""
    import json
    return json.loads((workspace(name) / "latest.json").read_text())


@server.tool()
def export_artifacts(name: str) -> str:
    """Locate the latest report, replay, data and validated configuration."""
    return str(workspace(name) / "runs" / get_results(name)["run"])


@server.tool()
def list_addons(name: str) -> dict:
    """List available and active rules."""
    from .addons import inventory, HOOKS
    return {**inventory(Project.open(name)), "inputs": HOOKS}


@server.tool()
def create_addon_draft(name: str, spec: dict) -> dict:
    """Save a numeric rule for user review. This never enables a rule."""
    from .addons import manage
    return manage(Project.open(name), "create", spec=spec)


@server.tool()
def review_addon(name: str, addon: str) -> dict:
    """Inspect an add-on. Trust requires the user's local interface."""
    from .addons import manage
    return manage(Project.open(name), "review", addon)


@server.tool()
def create_scenario(name: str, alternative: str, changes: dict) -> dict:
    """Copy a design and apply edits without changing baseline results."""
    return Project.open(name).scenario(changes, alternative).inspect()


@server.tool()
def compare_scenarios(name: str, approved_revision: str, baseline_name: str,
                      baseline_revision: str, replications: int = 3) -> dict:
    """Compare reviewed revisions with matched seeds and return paired intervals."""
    from .studies import compare
    project = Project.open(name)
    project.approve(approved_revision)
    return compare(project, baseline_name, baseline_revision, replications)


@server.tool()
def review_experiment(name: str, plan: dict) -> dict:
    """Check factors, constraints and budget. Return exact proposal for user review."""
    from .optimize import review
    return review(Project.open(name), plan)


@server.tool()
def run_experiment(name: str, approved_proposal: dict) -> dict:
    """After user approval evaluate matched runs and independently verify the best design."""
    from .optimize import run
    project = Project.open(name)
    project.approve(approved_proposal["revision"])
    return run(project, approved_proposal)
