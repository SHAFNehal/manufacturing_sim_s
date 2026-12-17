"""Bounded execution in a fresh process. Optional analysis begins after the run is saved."""
import multiprocessing as mp
import threading
import time
from uuid import uuid4

from .project import Project

_lock = threading.Lock()
jobs = {}


def _work(send, name, revision, settings, root, analyzing):
    from . import project as module
    module.PROJECTS = root
    try:
        project = Project.open(name)
        project.approve(revision)
        if "experiment" in settings:
            from .optimize import run
            run(project, settings["experiment"])
        elif "comparison" in settings:
            from .studies import compare
            compare(project, **settings["comparison"])
        else:
            def mark_saved():
                analyzing.value = True
            project.run(**settings, on_analysis=mark_saved)
        send.send(("done", "Results saved"))
    except Exception as exc:
        send.send(("error", str(exc)[:500]))
    finally:
        send.close()


def start(name, revision, settings, seconds=180):
    with _lock:
        if any(item["state"] == "running" for item in jobs.values()):
            raise ValueError("Another simulation is running.")
        if not 1 <= seconds <= 900:
            raise ValueError("Choose a timeout between 1 and 900 seconds.")
        ctx = mp.get_context("spawn")
        receive, send = ctx.Pipe(False)
        # A single writer marks the transition once. No waiters or locks are needed.
        analyzing = ctx.RawValue("b", False)
        process = ctx.Process(target=_work, daemon=True,
                              args=(send, name, revision, settings, Project.open(name).root.parent, analyzing))
        process.start()
        send.close()
        job = uuid4().hex
        if len(jobs) >= 100:
            jobs.pop(next(iter(jobs)))
        jobs[job] = {"state": "running", "process": process, "start": time.monotonic(), "message": "Simulating",
                     "analyzing": analyzing}

    def watch():
        process.join(seconds)
        if process.is_alive():
            process.terminate()
            process.join()
            status = "error", "Simulation timed out. Try a shorter duration."
        else:
            try:
                status = receive.recv()
            except EOFError:
                status = "error", "Simulation interrupted. The draft is saved."
        if status[0] == "error" and analyzing.value:
            status = "done", "Simulation saved. AI analysis interrupted."
        receive.close()
        with _lock:
            if jobs[job]["state"] == "running":
                jobs[job].update(state=status[0], message=status[1])

    threading.Thread(target=watch, daemon=True).start()
    return job


def status(job, cancel=False):
    with _lock:
        item = jobs[job]
        if item["state"] == "running":
            analyzing = item["analyzing"].value
            if analyzing:
                item["message"] = "Simulation saved. Generating AI interpretation…"
            if cancel:
                item["process"].terminate()
                if analyzing:
                    item.update(state="done", message="Simulation saved. AI analysis cancelled.")
                else:
                    item.update(state="cancelled", message="Cancelled")
        return {"state": item["state"], "message": item["message"],
                "elapsed": round(time.monotonic() - item["start"], 1)}
