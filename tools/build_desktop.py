"""Package the local launcher on the target OS. Run with uv and both extras."""
from pathlib import Path
import subprocess
import sys

root = Path(__file__).resolve().parents[1]
options = ["--windowed", "--onedir", "--clean", "--noconfirm", "--name", "Manufacturing Simulator",
           "--collect-data", "manufacturing_sim_s", "--collect-data", "imageio_ffmpeg",
           "--collect-all", "keyring", "--exclude-module", "IPython", "--exclude-module", "pytest",
           "--exclude-module", "mcp", "--exclude-module", "notebook", "--hidden-import", "matplotlib.backends.backend_agg"]
if sys.platform == "darwin":
    options.extend(["--osx-bundle-identifier", "com.shafnehal.manufacturing-sim-s"])
subprocess.run([sys.executable, "-m", "PyInstaller", *options, "tools/desktop_entry.py"], cwd=root, check=True)
