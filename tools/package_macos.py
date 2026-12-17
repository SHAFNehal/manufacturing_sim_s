"""Stage the bundle itself at the disk image root, with a drag-to-install link."""
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

root = Path(__file__).resolve().parents[1] / "dist"
bundle = root / "Manufacturing Simulator.app"
if __name__ == "__main__":
    with TemporaryDirectory(dir=root) as folder:
        subprocess.run(["ditto", bundle, Path(folder) / bundle.name], check=True)
        (Path(folder) / "Applications").symlink_to("/Applications", target_is_directory=True)
        image = root / "Simulator.dmg"
        subprocess.run(["hdiutil", "create", "-volname", "Manufacturing Simulator",
                        "-srcfolder", folder, "-format", "UDZO", image], check=True)
        subprocess.run(["hdiutil", "verify", image], check=True)
