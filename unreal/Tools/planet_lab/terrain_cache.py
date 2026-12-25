"""Reuse immutable Lab render chunks when only the art direction changes.

The first build owns a new, empty Shared/Geo_* directory. Never write into
an existing one, even after a crash or if Saved has been cleared. The maps
own their height fields, materials, water, scatter and gameplay settings.
"""
import hashlib
import json
import math
from pathlib import Path
import time


def signature(data, name, radius, settings, engine, no_fields, project):
    # Include the actual Windows editor binaries. On unsupported platforms
    # missing inputs disable reuse, instead of trusting a stale version tag.
    inputs = [1, name, radius, settings, engine, no_fields]
    digest = hashlib.sha256(json.dumps(inputs, sort_keys=True).encode())
    digest.update(hashlib.sha256(data).digest())
    for path in ("Binaries/Win64/UnrealEditor-Perihelion.dll",
                 "Binaries/Win64/UnrealEditor-PerihelionEditor.dll", "Config/DefaultEngine.ini"):
        digest.update(hashlib.sha256((project / path).read_bytes()).digest())
    return digest.hexdigest()


def chunk_names(name, count):
    # This is the builder's traversal order, not lexical package order.
    return [f"SM_{name}_Terrain_{face}_{i}_{j}" for face in range(6)
            for j in range(count) for i in range(count)]


def fingerprint(directory, names, token, limits):
    low, high = limits
    if not (math.isfinite(low) and math.isfinite(high) and -2000 < low < high < 2000):
        raise ValueError("invalid terrain height range")
    expected = [name + ".uasset" for name in names]
    if set(expected) != {p.name for p in directory.iterdir()}:
        raise ValueError("incomplete or unexpected terrain packages")
    digest = hashlib.sha256(json.dumps([token, limits, names]).encode())
    for filename in expected:
        digest.update(hashlib.sha256((directory / filename).read_bytes()).digest())
    return digest.hexdigest()


def check_mesh(ue, mesh, path):
    if (not isinstance(mesh, ue.StaticMesh) or mesh.get_path_name().split(".")[0] != path
            or len(mesh.get_editor_property("static_materials")) != 1 or mesh.get_material(0) is not None):
        raise ValueError(f"unexpected terrain mesh or material at {path}")
    return mesh


def bake(ue, body, folder, data, settings):
    builder = ue.PerihelionPlanetBuilder
    get = body.get_editor_property
    project = Path(ue.Paths.project_dir()).resolve()
    name = str(get("body_id"))
    start = time.perf_counter()
    if not name.startswith("lab_") or settings["collision_chunks_per_face"]:
        return builder.build_terrain(body, folder)
    try:
        no_fields = "-perihelionnodistancefields" in ue.SystemLibrary.get_command_line().lower()
        token = signature(data, name, get("radius_m"), settings,
                          ue.SystemLibrary.get_engine_version(), no_fields, project)
        relative = f"Perihelion/Lab/Shared/Geo_{token[:24]}"
        shared = "/Game/" + relative
        root = project / "Content" / relative
        manifest = project / "Saved/PlanetLab/Geometry" / (token + ".json")
        names = chunk_names(name, settings["render_chunks_per_face"])
        packages = names + [f"SM_{name}_Orbital"]
        directory = root / "Terrain"
        if root.exists() or manifest.exists():
            record = json.loads(manifest.read_text(encoding="utf-8"))
            limits = record["heights"]
            if record["digest"] != fingerprint(directory, packages, token, limits):
                raise ValueError("modified terrain packages")
            paths = [shared + "/Terrain/" + n for n in names]
            chunks = [check_mesh(ue, ue.EditorAssetLibrary.load_asset(path), path) for path in paths]
            # Only attach after checking *all* chunks. OrbitalTerrain is
            # editor read-only. Build the small orbital mesh in this map.
            for prop, value in (("terrain_min_m", limits[0]), ("terrain_max_m", limits[1]),
                                ("terrain_mesh", None), ("collision_chunks", []), ("terrain_chunks", chunks)):
                body.set_editor_property(prop, value)
            if not builder.build_orbital_terrain(body, folder):
                return False
            ue.log(f"[planet-lab] reused {len(chunks)} chunks {shared} in {time.perf_counter()-start:.3f}s")
            return True
        root.mkdir(parents=True, exist_ok=False)
    except (OSError, ValueError, KeyError, TypeError, RuntimeError, AttributeError) as exc:
        ue.log_warning(f"[planet-lab] private terrain bake ({exc})")
        return builder.build_terrain(body, folder)

    if not builder.build_terrain(body, shared):
        return False
    try:
        meshes = list(get("terrain_chunks")) + [get("orbital_terrain")]
        if len(meshes) != len(packages) or get("collision_chunks"):
            raise ValueError("inconsistent terrain bake")
        for mesh, asset in zip(meshes, packages):
            check_mesh(ue, mesh, shared + "/Terrain/" + asset)
        limits = [get("terrain_min_m"), get("terrain_max_m")]
        digest = fingerprint(directory, packages, token, limits)
        manifest.parent.mkdir(parents=True, exist_ok=True)
        with manifest.open("x", encoding="utf-8") as stream:
            json.dump(dict(heights=limits, digest=digest), stream)
        ue.log(f"[planet-lab] baked {len(names)} chunks {shared} in {time.perf_counter()-start:.3f}s")
    except (OSError, ValueError, TypeError, AttributeError, RuntimeError) as exc:
        ue.log_warning(f"[planet-lab] terrain not indexed ({exc})")
    return True
