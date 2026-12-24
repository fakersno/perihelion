"""System membership and preflight for both full and incremental map builds."""
import math


# Vesper/Vigil live in a different level and intentionally share Alabaster's orbit.
OPTIONAL_SYSTEM_PAIRS = (("Nacre", "NacreShard"), ("Alabaster", "Lull"))


def body_id(body):
    return str(body.get_editor_property("body_id")).lower()


def system_bodies(assets, root, core):
    result = list(core)
    for pair in OPTIONAL_SYSTEM_PAIRS:
        paths = [f"{root}/Bodies/DA_{name}" for name in pair]
        present = [assets.does_asset_exist(path) for path in paths]
        if any(present):
            if not all(present):
                raise RuntimeError(f"Incomplete system pair {pair}")
            for path in paths:
                body = assets.load_asset(path)
                if not body:
                    raise RuntimeError(f"Could not load {path}")
                result.append(body)
    return result


def validate_bodies(bodies):
    ids = set()
    orbits = {}
    tides = {}
    for body in bodies:
        key = body_id(body)
        if key in ("", "none") or key in ids:
            raise RuntimeError(f"Invalid or duplicate body id {key}")
        ids.add(key)
        get = body.get_editor_property
        if get("tide_amplitude_m") > 0:
            collection = get("tide_collection")
            if not collection or collection.get_path_name() in tides:
                raise RuntimeError(f"Missing or shared tide collection on {key}")
            tides[collection.get_path_name()] = key
        if get("orbit_radius_m") > 0:
            # Same parent and orbital elements imply coincident centres at all times.
            orbit = (str(get("parent_id")).lower(), get("orbit_radius_m"), get("orbit_period_s"),
                     round(get("orbit_phase_rad") % math.tau, 8), get("orbit_tilt_rad"), get("orbit_eccentricity"))
            if orbit in orbits:
                raise RuntimeError(f"Coincident orbits for {orbits[orbit]} and {key}")
            orbits[orbit] = key
    for body in bodies:
        get = body.get_editor_property
        if get("orbit_radius_m") > 0 and str(get("parent_id")).lower() not in ids:
            raise RuntimeError(f"Missing parent of {body_id(body)}")
        if get("tide_amplitude_m") > 0 and str(get("tide_body")).lower() not in ids:
            raise RuntimeError(f"Missing tide source of {body_id(body)}")


def sync_bodies(ue, actors, bodies):
    """Keep actor identities and user-added bodies. Validate the entire result before editing."""
    existing = {}
    definitions = {}
    for actor in actors.get_all_level_actors():
        if not isinstance(actor, ue.PerihelionBody):
            continue
        definition = actor.get_editor_property("definition")
        if not definition:
            raise RuntimeError(f"Missing definition on {actor.get_name()}")
        key = body_id(definition)
        if key in existing:
            raise RuntimeError(f"Duplicate System actor {key}")
        existing[key] = actor
        definitions[key] = definition
    incoming = {body_id(body): body for body in bodies}
    if len(incoming) != len(bodies):
        raise RuntimeError("Duplicate incoming body id")
    definitions.update(incoming)
    validate_bodies(definitions.values())
    for key, definition in incoming.items():
        actor = existing.get(key) or actors.spawn_actor_from_class(ue.PerihelionBody, ue.Vector())
        actor.set_actor_label(str(definition.get_editor_property("display_name")))
        actor.set_editor_property("definition", definition)
        actor.rebuild()
