"""Execute student notebooks from a clean kernel without saving cell outputs."""

from __future__ import annotations

from pathlib import Path
import sys

import nbformat
from nbclient import NotebookClient


ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    arguments = list(sys.argv[1:])
    collection = "instructor" if "--instructor" in arguments else "student"
    arguments = [item for item in arguments if item != "--instructor"]
    patterns = arguments or ["*.ipynb"]
    notebooks = sorted(
        {path for pattern in patterns for path in (ROOT / "labs" / collection).glob(pattern)}
    )
    for path in notebooks:
        print(f"EXECUTE {path.name}", flush=True)
        notebook = nbformat.read(path, as_version=4)
        client = NotebookClient(
            notebook,
            timeout=600,
            kernel_name="python3",
            resources={"metadata": {"path": str(ROOT)}},
        )
        client.execute()
        print(f"PASS {path.name}", flush=True)


if __name__ == "__main__":
    main()
