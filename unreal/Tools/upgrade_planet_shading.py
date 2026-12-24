"""Upgrade generated cloud and ocean materials in place in a separate UE editor.

Run with -ExecutePythonScript=<project>/Tools/upgrade_planet_shading.py after
compiling the project. Does not regenerate terrain, maps, or body definitions.
"""
from pathlib import Path
import runpy

import unreal


if __name__ == "__main__":
    project = Path(unreal.Paths.project_dir()).resolve()
    build = runpy.run_path(str(project / "Tools/build_slice.py"))
    build["upgrade_cloud_material"]()
    build["refresh_ocean_shading"]()
    unreal.log("[planet-qa] Shading upgrade complete")
