# Solar system pipeline

`build_solar.py` builds the full solar system inside Unreal Editor: the Sun, eight planets,
Earth's Moon, Io, Europa and Titan, their orbits and physical parameters, procedural materials,
terrain and ocean meshes, body-definition assets, and the `SolarSystem` map.

## Offline terrain field

Earth's terrain field is the baked input the solar generator reads. Regenerate it from the
repository root with the standalone terrain tool (`uv` or Python with numpy, numba and scipy):

```sh
unreal/Tools/terrain/run.sh solar.py
```

It writes `unreal/SourceAssets/Solar/earth.ephf` (about 9 MB).

## Editor build

Requires Unreal Engine 5.8.3 and the project modules under `unreal/Source/`
(`Perihelion`, `PerihelionEditor`, `PerihelionShaders`); the UE C++ module code, config and
`Perihelion.uproject` are included in this repository, while generated Content assets and
third-party plugins are not. From the `unreal/` project root:

```bat
UnrealEditor-Cmd.exe Perihelion.uproject -unattended -nullrhi -ddc=PerihelionLocal ^
    -ExecutePythonScript=Tools/build_solar.py
```

The generator reuses the base-slice resources built by `build_slice.py` (surface scans,
ground-cover rules, weather, water and input resources), so generate the base slice first.
`build_solar.py` keys terrain by settings, radius and height-field digest; increment the
geology stamp in the script when changing native feature math. Verify with the
`Perihelion.Planet` automation tests.

## Worlds

- The Sun and the four giant planets (Jupiter, Saturn, Uranus, Neptune) use procedural cloud /
  plasma shaders on a sphere mesh; gas giants have no walking surface.
- Mercury, Venus, Earth, Mars, the Moon, Io, Europa and Titan combine procedural geology
  (impact fields, ridges, rifts, shield volcanoes, noise layers) with the terrain builder.
- Earth additionally uses the baked ocean-world height field (`earth.ephf`) with erosion,
  drainage, climate masks, local waves and lunar tides.
- Radii, distances and periods are independently compressed for traversal; the values are
  defined in `WORLDS` at the top of `build_solar.py`.
