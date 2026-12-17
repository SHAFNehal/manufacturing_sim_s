"""Create offline teaching assets from the same code and notebooks used in class."""
from html import unescape
import json
from pathlib import Path
from runpy import run_path
from tempfile import TemporaryDirectory

from mkdocs.plugins import event_priority
from mkdocs.structure.files import File

from manufacturing_sim_s import Constant, Costs, export_comparison
from manufacturing_sim_s.viewer import render_viewer

ROOT = Path(__file__).resolve().parents[1]


def on_files(files, config):
    for folder, pattern in (("labs/student", "*.ipynb"), ("examples", "*.py")):
        for source in sorted((ROOT / folder).glob(pattern)):
            files.append(File.generated(config, source.relative_to(ROOT).as_posix(),
                                        abs_src_path=str(source)))

    files.append(File.generated(config, "assets/sketch.svg",
                                abs_src_path=str(ROOT / "src/manufacturing_sim_s/ai/web/sketch.svg")))
    build_line = run_path(str(ROOT / "examples/custom_layout.py"))["build"]
    line = build_line().run(duration=3600, seed=42)
    files.append(File.generated(config, "demo/assembly.html", content=render_viewer(line)))
    build_factory = run_path(str(ROOT / "examples/smart_factory_v1.py"))["build"]
    factory = build_factory().run(duration=3600, warm_up=300, seed=42)
    files.append(File.generated(config, "demo/factory.html", content=render_viewer(factory)))
    build_study = run_path(str(ROOT / "examples/operations_study.py"))["build"]
    groups = [build_study(f"{n} per cycle", n).run_replications(5, duration=600, seed=42)
              for n in (2, 4)]
    with TemporaryDirectory() as tmp:
        comparison = export_comparison(groups, Path(tmp) / "batches.html",
                                       costs=Costs(price=18, purchase=12000, wage=28))
        files.append(File.generated(config, "demo/batches.html", content=comparison.read_bytes()))
        rollers = run_path(str(ROOT / "examples/roller_factory.py"))
        shifts = [rollers["simulate"](point)[0] for point in rollers["POLICIES"].values()]
        comparison = export_comparison(shifts, Path(tmp) / "rollers.html", costs=rollers["COSTS"])
        files.append(File.generated(config, "demo/rollers.html", content=comparison.read_bytes()))
    return files


@event_priority(-100)
def on_post_build(config):
    # A local script keeps search usable under file://, where browsers block JSON fetches.
    directory = Path(config.site_dir) / "search"
    entries = json.loads((directory / "search_index.json").read_text(encoding="utf-8"))["docs"]
    for entry in entries:
        entry["title"] = unescape(entry["title"])
        entry["text"] = unescape(entry["text"])
    script = "window.guideIndex = " + json.dumps(entries, separators=(",", ":")) + ";"
    (directory / "index.js").write_text(script, encoding="utf-8")


def on_page_context(context, page, **kwargs):
    """Precompute the slider's eleven runs so no Python runtime is needed in the browser."""
    if page.is_homepage:
        build = run_path(str(ROOT / "examples/custom_layout.py"))["build"]
        context["trials"] = []
        for seconds in range(55, 106, 5):
            plant = build()
            station = next(c for c in plant.components if c.name == "Assembly")
            station.processing_time = Constant(seconds)
            result = plant.run(duration=3600, seed=42)
            if result.units_produced != 48 or result.stalls:
                raise ValueError("Recheck the homepage example's shipment count.")
            context["trials"].append(dict(seconds=f"{seconds} s",
                                          lead=f"{result.average_lead_time / 60:.1f} min",
                                          wip=f"{result.average_wip:.1f} parts",
                                          elapsed=f"{result.elapsed_time / 60:.1f} min"))
    return context
