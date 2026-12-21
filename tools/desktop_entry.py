"""PyInstaller entry point, including a non-interactive packaged-app check."""
if __name__ == "__main__":
    import multiprocessing
    multiprocessing.freeze_support()
    import os
    import sys
    os.environ["MPLBACKEND"] = "Agg"
    if "--self-test" in sys.argv:
        import tempfile
        from pathlib import Path
        import time
        with tempfile.TemporaryDirectory() as home:
            os.environ["MFG_HOME"] = home
            from manufacturing_sim_s.ai import Project, jobs
            from manufacturing_sim_s.viewer import refresh_replay
            from manufacturing_sim_s.ai.sample import machining_draft
            from manufacturing_sim_s.ai.webapp import WEB, make_app
            from manufacturing_sim_s.ai.desktop import launch
            import tkinter
            make_app("test", "http://127.0.0.1:8080")
            for path in [WEB / "index.html", WEB / "app.js", WEB / "editor.js", WEB.parent.parent / "library_logo.png"]:
                if not path.is_file():
                    raise FileNotFoundError(path)
            p = Project(machining_draft()).edit({"components.mill.processing_time": .75})
            job = jobs.start(p.name, p.revision, {"duration": 600}, 90)
            while jobs.status(job)["state"] == "running":
                time.sleep(.1)
            if jobs.status(job)["state"] != "done":
                raise RuntimeError(jobs.status(job)["message"])
            replay = next((p.root / "runs").glob("*/viewer.html"))
            current = replay.read_text(encoding="utf8")
            replay.write_text(current.replace("<title>", "<title>Old viewer "), encoding="utf8")
            if refresh_replay(replay) != current or "sh * 0.12" in current:
                raise RuntimeError("Packaged viewer failed the saved replay check.")
    else:
        from manufacturing_sim_s.ai.desktop import main
        main()
