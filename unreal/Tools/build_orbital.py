"""Add the optional whole-body mesh to existing terrain bakes in an isolated editor."""
from pathlib import PurePosixPath

import unreal


def main():
    assets = unreal.get_editor_subsystem(unreal.EditorAssetSubsystem)
    updated = 0
    for folder in ("Bodies", "Solar"):
        for path in sorted(assets.list_assets("/Game/Perihelion/" + folder, recursive=False)):
            if not PurePosixPath(path).name.startswith("DA_"):
                continue
            body = assets.load_asset(path)
            if not isinstance(body, unreal.PerihelionBodyDefinition):
                continue
            chunks = body.get_editor_property("terrain_chunks")
            if not chunks or body.get_editor_property("orbital_terrain"):
                continue
            if not all(chunks):
                raise RuntimeError(f"Incomplete terrain on {path}")
            target = PurePosixPath(chunks[0].get_path_name()).parent
            if target.name != "Terrain":
                raise RuntimeError(f"Unexpected terrain folder {target}")
            if not unreal.PerihelionPlanetBuilder.build_orbital_terrain(body, str(target.parent)):
                raise RuntimeError(f"Orbital terrain failed for {path}")
            if not assets.save_loaded_asset(body):
                raise RuntimeError(f"Failed to save {path}")
            updated += 1
            unreal.log(f"[orbital] {path} ({len(chunks)} chunks)")
    unreal.log(f"[orbital] finished, updated {updated} definitions")


if __name__ == "__main__":
    main()
